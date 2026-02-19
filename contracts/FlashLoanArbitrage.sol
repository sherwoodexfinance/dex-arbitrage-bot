// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

import "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import "@openzeppelin/contracts/security/ReentrancyGuard.sol";
import "@openzeppelin/contracts/access/Ownable.sol";

/**
 * @title FlashLoanArbitrage
 * @notice Executes arbitrage using flash loans from Aave V3
 * @dev Supports multiple DEX routers for arbitrage paths
 */
contract FlashLoanArbitrage is ReentrancyGuard, Ownable {
    using SafeERC20 for IERC20;

    // Aave Pool addresses per chain
    mapping(uint256 => address) public aavePools;
    
    // Approved DEX routers
    mapping(address => bool) public approvedRouters;
    
    // Events
    event ArbitrageExecuted(
        address indexed tokenBorrowed,
        uint256 amountBorrowed,
        uint256 profit,
        address[] path,
        address[] routers
    );
    
    event FlashLoanReceived(
        address indexed asset,
        uint256 amount,
        uint256 premium
    );

    constructor() {
        // Aave V3 Pool addresses
        aavePools[8453] = 0x3686e0F0a7293ADd729f74A3b2Bf5FdD8a7F5F4E; // BASE
        aavePools[56] = 0x4F01AeD16D97E3aB5ab2B501154DC9bb0F1A5A2C; // BNB Chain
    }

    modifier onlyAavePool() {
        uint256 chainId;
        assembly {
            chainId := chainid()
        }
        require(msg.sender == aavePools[chainId], "Only Aave Pool can call");
        _;
    }

    /**
     * @notice Execute flash loan arbitrage
     * @param asset Token to borrow
     * @param amount Amount to borrow
     * @param params Encoded arbitrage params (paths, routers, amounts)
     */
    function executeFlashLoan(
        address asset,
        uint256 amount,
        bytes calldata params
    ) external onlyOwner nonReentrant {
        uint256 chainId;
        assembly {
            chainId := chainid()
        }
        
        address pool = aavePools[chainId];
        require(pool != address(0), "Aave not deployed on this chain");
        
        address[] memory assets = new address[](1);
        assets[0] = asset;
        
        uint256[] memory amounts = new uint256[](1);
        amounts[0] = amount;
        
        uint256[] memory interestRateModes = new uint256[](1);
        interestRateModes[0] = 0; // 0 = no debt, flash loan
        
        bytes memory encodedParams = abi.encode(params, msg.sender);
        
        IPool(pool).flashLoan(
            address(this),
            assets,
            amounts,
            interestRateModes,
            address(0),
            encodedParams,
            0
        );
    }

    /**
     * @notice Called by Aave after flash loan is received
     * @dev Execute arbitrage and repay loan
     */
    function executeOperation(
        address asset,
        uint256 amount,
        uint256 premium,
        address initiator,
        bytes calldata params
    ) external onlyAavePool returns (bool) {
        require(initiator == address(this), "Invalid initiator");
        
        emit FlashLoanReceived(asset, amount, premium);
        
        // Decode arbitrage params
        (
            address[] memory path,
            address[] memory routers,
            uint24[] memory fees
        ) = abi.decode(params, (address[], address[], uint24[]));
        
        // Execute arbitrage trades
        uint256 profit = _executeArbitrage(asset, amount, path, routers, fees);
        
        // Approve repayment to Aave
        uint256 amountOwed = amount + premium;
        IERC20(asset).safeApprove(msg.sender, amountOwed);
        
        emit ArbitrageExecuted(asset, amount, profit, path, routers);
        
        return true;
    }

    /**
     * @notice Execute the actual arbitrage trades
     * @return profit Amount of profit made
     */
    function _executeArbitrage(
        address startToken,
        uint256 startAmount,
        address[] memory path,
        address[] memory routers,
        uint24[] memory fees
    ) internal returns (uint256 profit) {
        uint256 currentAmount = startAmount;
        
        for (uint256 i = 0; i < routers.length; i++) {
            address router = routers[i];
            require(approvedRouters[router], "Router not approved");
            
            // Build swap path
            address[] memory swapPath = new address[](2);
            swapPath[0] = path[i];
            swapPath[1] = path[i + 1];
            
            // Approve tokens
            IERC20(path[i]).safeApprove(router, currentAmount);
            
            // Execute swap
            uint256[] memory amounts = IRouter(router).getAmountsOut(currentAmount, swapPath);
            
            IRouter(router).swapExactTokensForTokens(
                currentAmount,
                amounts[1], // min amount out (no slippage protection in contract)
                swapPath,
                address(this),
                block.timestamp
            );
            
            currentAmount = amounts[1];
        }
        
        // Calculate profit
        require(currentAmount >= startAmount, "No profit made");
        profit = currentAmount - startAmount;
    }

    /**
     * @notice Approve a DEX router for trading
     */
    function approveRouter(address router) external onlyOwner {
        approvedRouters[router] = true;
    }

    /**
     * @notice Withdraw tokens from contract
     */
    function withdraw(address token, uint256 amount) external onlyOwner {
        IERC20(token).safeTransfer(msg.sender, amount);
    }

    /**
     * @notice Update Aave pool address for a chain
     */
    function setAavePool(uint256 chainId, address pool) external onlyOwner {
        aavePools[chainId] = pool;
    }
}

interface IPool {
    function flashLoan(
        address receiverAddress,
        address[] calldata assets,
        uint256[] calldata amounts,
        uint256[] calldata interestRateModes,
        address onBehalfOf,
        bytes calldata params,
        uint16 referralCode
    ) external;
}

interface IRouter {
    function swapExactTokensForTokens(
        uint256 amountIn,
        uint256 amountOutMin,
        address[] calldata path,
        address to,
        uint256 deadline
    ) external returns (uint256[] memory amounts);
    
    function getAmountsOut(
        uint256 amountIn,
        address[] calldata path
    ) external view returns (uint256[] memory amounts);
}
