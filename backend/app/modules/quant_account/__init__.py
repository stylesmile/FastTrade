"""多市场交易所密钥与持仓管理 | Exchange credentials and positions for all markets.

web3（币安）/ A股（XTP）/ 期货（CTP）共用同一套模型与服务，通过 ``market`` 字段隔离数据。
密钥明文只在写入时加密、运行时解密到内存；任何查询响应都不返回密钥本体。
"""
