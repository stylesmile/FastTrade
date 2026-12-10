"""量化与账户菜单初始化：向既有数据库幂等补入量化菜单树与账户管理目录 | Quant & account menu initialization: idempotently add quant menu trees and the account directory.

新库的菜单来自 `sql/sys_menu.json`（已包含 web3-量化 / 量化-A股 / 量化-期货 / 账户管理），
New databases get their menus from `sql/sys_menu.json` (already including web3 Quant / Quant A-share / Quant Futures / Account Management).
既有库因种子数据「表已有数据则跳过」机制不会自动获得新菜单。本模块提供幂等命令。
Existing databases do not automatically receive new menus due to the seed data "skip when table is non-empty" mechanism. This module provides an idempotent command.

用法 / Usage:
    uv run python main.py quant init-menu --env=dev

主要流程 / Main flow:
1. 先软删除旧的 /quant 目录及其子项，避免与 web3-量化重复 | Soft-delete the legacy /quant directory and its children to avoid duplication with web3 Quant.
2. 遍历 QUANT_MENU_TREE，对目录与子页面执行存在即同步、缺失即创建的幂等补入 | Iterate QUANT_MENU_TREE and idempotently sync existing or create missing directories and pages.
3. 返回新建与跳过数量供 CLI 输出 | Return created and skipped counts for the CLI to print.
"""

from sqlalchemy import select  # 导入 select，用于构造 ORM 查询 | Import select to build ORM queries
from sqlalchemy.ext.asyncio import AsyncSession  # 导入异步会话类型，用于函数参数注解 | Import the async session type for function parameter annotation

from app.core.base_model import MappedBase  # 导入映射基类，供模型发现使用 | Import the mapped base class used for model discovery
from app.modules.system.menu.model import MenuModel  # 导入菜单 ORM 模型 | Import the menu ORM model
from app.utils.import_util import ImportUtil  # 导入导入工具类，用于发现并加载模型 | Import the utility used to discover and load models

# 导入全部模型，确保 MenuModel.roles 的 secondary 等跨模块关系可解析 | Import all models so cross-module relationships such as MenuModel.roles secondary can be resolved
ImportUtil.find_models(MappedBase)  # 触发模型发现与注册 | Trigger model discovery and registration


def _page(name, permission, route_name, route_path, component, icon, order, description):
    """构造页面节点 | Build a page node.

    用途 / Purpose: 把页面参数封装为菜单字典（type=2 页面）| Wrap page parameters into a menu dict (type=2 page).

    参数 / Parameters:
        name: 页面名称，同时作为标题 | Page name, also used as the title.
        permission: 权限标识字符串 | Permission identifier string.
        route_name: 前端路由名称 | Frontend route name.
        route_path: 前端路由路径 | Frontend route path.
        component: 前端组件路径 | Frontend component path.
        icon: 菜单图标标识 | Menu icon identifier.
        order: 排序序号 | Sort order number.
        description: 菜单描述 | Menu description.

    返回 / Returns:
        表示页面节点的字典 | A dict representing the page node.

    流程 / Logic: 返回包含固定 type=2、status=0、keep_alive=True 等默认值的字典 | Return a dict with fixed defaults such as type=2, status=0 and keep_alive=True.
    """
    return {  # 构造并返回页面字典 | Build and return the page dict
        "name": name,  # 页面名称 | Page name
        "type": 2,  # 节点类型 2 表示页面 | Node type 2 means page
        "icon": icon,  # 菜单图标 | Menu icon
        "order": order,  # 排序序号 | Sort order
        "permission": permission,  # 权限标识 | Permission identifier
        "route_name": route_name,  # 路由名称 | Route name
        "route_path": route_path,  # 路由路径 | Route path
        "component_path": component,  # 组件路径 | Component path
        "status": 0,  # 状态 0，正常显示 | Status 0, shown normally
        "keep_alive": True,  # 是否缓存页面组件 | Whether to keep the page component alive
        "hidden": False,  # 是否隐藏菜单 | Whether the menu is hidden
        "always_show": False,  # 是否总是显示 | Whether to always show
        "title": name,  # 显示标题，与名称相同 | Display title, same as name
        "affix": False,  # 是否固定在标签栏 | Whether to affix to the tab bar
        "redirect": None,  # 页面无重定向 | No redirect for a page
        "description": description,  # 菜单描述 | Menu description
    }  # 页面字典构造结束 | End of the page dict


def _button(name, permission, order, description):
    """构造按钮节点 | Build a button node.

    用途 / Purpose: 把按钮级权限封装为菜单字典（type=3 按钮），供角色授权树勾选 | Wrap a button-level
    permission as a type=3 menu node so it can be selected in the role authorization tree.

    参数 / Parameters:
        name: 按钮名称，同时作为标题 | Button name and title.
        permission: 权限标识字符串 | Permission identifier string.
        order: 排序序号 | Sort order.
        description: 菜单描述 | Description.

    返回 / Returns:
        表示按钮节点的字典 | A dict representing the button node.
    """
    return {
        "name": name,
        "type": 3,
        "icon": None,
        "order": order,
        "permission": permission,
        "route_name": None,
        "route_path": None,
        "component_path": None,
        "status": 0,
        "keep_alive": True,
        "hidden": False,
        "always_show": False,
        "title": name,
        "affix": False,
        "redirect": None,
        "scope": "web",
        "description": description,
    }


def _directory(name, route_name, route_path, icon, order, description, children):
    """构造目录节点 | Build a directory node.

    用途 / Purpose: 把目录参数与子菜单封装为菜单字典（type=1 目录）| Wrap directory parameters and children into a menu dict (type=1 directory).

    参数 / Parameters:
        name: 目录名称，同时作为标题 | Directory name, also used as the title.
        route_name: 前端路由名称 | Frontend route name.
        route_path: 前端路由路径 | Frontend route path.
        icon: 菜单图标标识 | Menu icon identifier.
        order: 排序序号 | Sort order number.
        description: 菜单描述 | Menu description.
        children: 子页面节点列表 | List of child page nodes.

    返回 / Returns:
        表示目录节点的字典，含 _children 内部键 | A dict representing the directory node, with an internal _children key.

    流程 / Logic: 返回 type=1、always_show=True 的字典，重定向指向第一个子项，并用 _children 暂存子菜单 | Return a type=1, always_show=True dict whose redirect points to the first child and which stores children under _children.
    """
    return {  # 构造并返回目录字典 | Build and return the directory dict
        "name": name,  # 目录名称 | Directory name
        "type": 1,  # 节点类型 1 表示目录 | Node type 1 means directory
        "icon": icon,  # 菜单图标 | Menu icon
        "order": order,  # 排序序号 | Sort order
        "permission": None,  # 目录本身不绑定权限 | Directory itself has no permission
        "route_name": route_name,  # 路由名称 | Route name
        "route_path": route_path,  # 路由路径 | Route path
        "component_path": None,  # 目录无组件路径 | Directory has no component path
        "status": 0,  # 状态 0，正常显示 | Status 0, shown normally
        "keep_alive": True,  # 是否缓存 | Whether to keep alive
        "hidden": False,  # 是否隐藏 | Whether hidden
        "always_show": True,  # 目录总是显示 | Directory always shown
        "title": name,  # 显示标题 | Display title
        "affix": False,  # 是否固定标签 | Whether affixed
        "redirect": f"{route_path}/{children[0]['route_path']}",  # 重定向到第一个子项路径 | Redirect to the first child's route path
        "scope": "web",  # 作用域为 web | Scope is web
        "description": description,  # 菜单描述 | Menu description
        "_children": children,  # 内部键，保存子菜单供后续入库使用 | Internal key holding child menus for later persistence
    }  # 目录字典构造结束 | End of the directory dict


WEB3_BACKTEST_PAGE = _page("web3-量化-回测", "module_quant:backtest:query", "QuantBacktest", "backtest",  # 回测页面：名称、权限、路由名、路径 | Backtest page: name, permission, route name, path
                           "module_quant/backtest/index", "ri:line-chart-line", 3, "策略回测配置与结果查看")  # 回测页面：组件、图标、排序、描述 | Backtest page: component, icon, order, description
WEB3_BACKTEST_PAGE["_children"] = [  # 回测页下挂按钮级权限节点 | Attach button-level permission nodes under the backtest page
    _button("删除", "module_quant:backtest:delete", 1, "删除回测记录"),
]  # 按钮节点结束 | End of button nodes


def _paper_page() -> dict:
    """构造模拟盘页面及其按钮级权限节点（审计 U1）。

    模拟盘权限独立于实盘：页面 ``module_quant:paper:query``，按钮为
    ``module_quant:paper:{create,update,start,run,delete}``，与后端 paper 模式校验一致。
    """
    page = _page("web3-量化-模拟盘", "module_quant:paper:query", "QuantPaper", "paper", "module_quant/paper/index", "ri:play-circle-line", 4, "虚拟资金实时策略验证")
    page["_children"] = [
        _button("创建", "module_quant:paper:create", 1, "创建模拟盘实例"),
        _button("编辑", "module_quant:paper:update", 2, "编辑模拟盘实例"),
        _button("启停", "module_quant:paper:start", 3, "启动/停止模拟盘实例"),
        _button("运行一次", "module_quant:paper:run", 4, "手动运行一次模拟盘 tick"),
        _button("删除", "module_quant:paper:delete", 5, "删除模拟盘实例"),
    ]
    return page

def _live_page() -> dict:
    """构造实盘页面及其按钮级权限节点，含真实交易权限（审计新增）。

    实盘页权限 ``module_quant:live:query``，按钮为
    ``module_quant:live:{create,update,start,run,delete,real}``。其中 ``live:real``
    是真实下单最后一道护栏（runtime/controller.py 强制校验），必须像 position:live
    一样挂到菜单树，否则非超管角色无法通过 UI 授予，启动真单实例必 403。
    """
    page = _page("web3-量化-实盘", "module_quant:live:query", "QuantLive", "live", "module_quant/live/index", "ri:exchange-2-line", 5, "币安实盘交易（默认 dry-run）")
    page["_children"] = [
        _button("创建", "module_quant:live:create", 1, "创建实盘实例"),
        _button("编辑", "module_quant:live:update", 2, "编辑实盘实例"),
        _button("启停", "module_quant:live:start", 3, "启动/停止实盘实例"),
        _button("运行一次", "module_quant:live:run", 4, "手动运行一次实盘 tick"),
        _button("删除", "module_quant:live:delete", 5, "删除实盘实例"),
        _button("真实交易", "module_quant:live:real", 6, "允许 dry_run=false 的真实下单（最后护栏）"),
    ]
    return page


WEB3_MENU = _directory(  # 构造 web3-量化菜单树 | Build the web3 Quant menu tree
    "web3-量化", "Web3Quant", "/web3-quant", "ri:bar-chart-2-line", 8,  # 目录基础参数：名称、路由名、路径、图标、排序 | Directory base params: name, route name, path, icon, order
    "Web3 量化：币安数据下载、回测、模拟盘与实盘",  # 目录描述 | Directory description
    [  # 子页面列表 | List of child pages
        _page("web3-量化-下载", "module_quant:data:query", "QuantDownload", "download",  # 下载页面：名称、权限、路由名、路径 | Download page: name, permission, route name, path
              "module_quant/download/index", "ri:download-2-line", 1, "币安数据下载与本地 CSV 导入"),  # 下载页面：组件、图标、排序、描述 | Download page: component, icon, order, description
        _page("web3-量化-图表", "module_quant:data:query", "QuantChart", "chart",  # 图表页面：名称、权限、路由名、路径 | Chart page: name, permission, route name, path
              "module_quant/chart/index", "ri:bar-chart-line", 2, "已下载数据的 K 线与成交量图表"),  # 图表页面：组件、图标、排序、描述 | Chart page: component, icon, order, description
        WEB3_BACKTEST_PAGE,  # 回测页面（含删除按钮权限）| Backtest page (with delete button permission)
        _paper_page(),  # 模拟盘页面（审计 U1）：独立 module_quant:paper:* 权限，含按钮级权限节点
        _live_page(),  # 实盘页面：独立 module_quant:live:* 权限，含 live:real 真实交易按钮节点
        _page("web3-量化-密钥", "module_quant:key:query", "QuantKey", "key",  # 密钥管理页面 | Credential management page
              "module_quant/key/index", "ri:key-2-line", 6, "交易所密钥管理（加密存储）"),  # 密钥页面：组件、图标、排序、描述 | Key page: component, icon, order, description
        _page("web3-量化-持仓", "module_quant:position:query", "QuantPosition", "position",  # 持仓管理页面 | Position management page
              "module_quant/position/index", "ri:briefcase-2-line", 7, "持仓登记与校正"),  # 持仓页面：组件、图标、排序、描述 | Position page: component, icon, order, description
        _page("web3-量化-模拟盘持仓", "module_quant:position:query", "QuantPaperPosition", "paper-position",  # 模拟盘持仓快照 | Paper account snapshot page
              "module_quant/paper-position/index", "ri:wallet-3-line", 8, "demo-api/demo-fapi 账户余额与合约持仓"),  # 模拟盘持仓：组件、图标、排序、描述 | Paper position: component, icon, order, description
        _page("web3-量化-实盘持仓", "module_quant:position:query", "QuantLivePosition", "live-position",  # 实盘持仓快照 | Live account snapshot page
              "module_quant/live-position/index", "ri:wallet-line", 9, "api.binance.com 账户余额与合约持仓"),  # 实盘持仓：组件、图标、排序、描述 | Live position: component, icon, order, description
    ],  # 子页面列表结束 | End of the child page list
)  # web3-量化菜单树构造结束 | End of the web3 Quant menu tree

# 实盘持仓页的额外权限按钮（审计 M20）：/exchange-positions?env=live 端点除 position:query
# 外还要求 module_quant:position:live。此前菜单树没有该权限节点，角色无法通过 UI 授予，
# 导致非超管用户即使能看见实盘持仓页也会 403（表现为"配了密钥却不生效"）。
for _node in WEB3_MENU["_children"]:  # 遍历 web3 子页面 | Iterate web3 child pages
    if _node.get("route_path") == "live-position":  # 命中实盘持仓页 | Match live position page
        _node["_children"] = [  # 挂按钮权限节点 | Attach button permission
            _button("查看实盘持仓", "module_quant:position:live", 1, "允许读取真实币安账户余额与持仓"),
        ]  # 按钮节点结束 | End of button nodes
        break  # 只需处理一次 | Process once


def _market_menu(name, route_name, route_path, icon, order, description, prefix, perm_prefix):
    """构造 A股/期货市场的菜单树（五个页面） | Build a market menu tree for A-share or futures (five pages).

    用途 / Purpose: 按市场参数生成一套结构统一的量化菜单树 | Generate a uniformly structured quant menu tree from market parameters.

    参数 / Parameters:
        name: 菜单名称，同时作为标题 | Menu name, also used as the title.
        route_name: 前端路由名称 | Frontend route name.
        route_path: 前端路由路径 | Frontend route path.
        icon: 菜单图标标识 | Menu icon identifier.
        order: 排序序号 | Sort order number.
        description: 菜单描述 | Menu description.
        prefix: 子路由名称前缀（如 QuantAStock）| Child route name prefix (e.g. QuantAStock).
        perm_prefix: 权限与组件路径前缀（如 module_quant_astock）| Permission and component path prefix (e.g. module_quant_astock).

    返回 / Returns:
        表示市场目录节点的字典，含五个子页面 | A dict representing the market directory node with five child pages.

    流程 / Logic: 根据 specs 列表推导生成五个子页面，再交给 _directory 组装为目录 | Derive five child pages from the specs list comprehension, then assemble them into a directory via _directory.
    """
    # component 前缀必须与前端 views 目录名一致（module_quant_astock / module_quant_futures）， | The component prefix must match the frontend views directory name (module_quant_astock / module_quant_futures),
    # 不能由路由前缀 lower() 推导（QuantAStock -> quantastock 会丢下划线）。 | it cannot be derived by lowercasing the route prefix (QuantAStock -> quantastock loses the underscore).
    component_prefix = perm_prefix  # 组件路径前缀，取值 module_quant_astock / module_quant_futures | Component path prefix, one of module_quant_astock / module_quant_futures
    specs = [  # 五个子页面的规格列表：键、图标、描述 | Spec list for the five child pages: key, icon, description
        ("data", "ri:download-2-line", "数据下载与本地 CSV 导入"),  # 数据下载页面规格 | Data download page spec
        ("chart", "ri:bar-chart-line", "已下载数据的 K 线与成交量图表"),  # 图表页面规格 | Chart page spec
        ("backtest", "ri:line-chart-line", "策略回测配置与结果查看"),  # 回测页面规格 | Backtest page spec
        ("paper", "ri:play-circle-line", "虚拟资金实时策略验证"),  # 模拟盘页面规格 | Paper page spec
        ("live", "ri:exchange-2-line", "实盘交易（可插拔柜台适配层）"),  # 实盘页面规格 | Live page spec
        ("key", "ri:key-2-line", "交易所密钥管理（加密存储）"),  # 密钥管理页面规格 | Credential page spec
        ("position", "ri:briefcase-2-line", "持仓登记与校正"),  # 持仓管理页面规格 | Position page spec
    ]  # 子页面规格列表结束 | End of the child page spec list
    children = [  # 由规格列表推导生成子页面节点 | Build child page nodes from the spec list comprehension
        _page(f"{name}-{key}", f"{perm_prefix}:{key}:query", f"{prefix}{key.title()}", key,  # 页面名称、权限、路由名与路径 | Page name, permission, route name and path
              f"{component_prefix}/{key}/index", icon, idx, desc)  # 组件路径、图标、排序与描述 | Component path, icon, order and description
        for idx, (key, icon, desc) in enumerate(specs, start=1)  # 从 1 开始枚举规格作为排序序号 | Enumerate specs from 1 as the sort order
    ]  # 子页面节点列表结束 | End of the child page node list
    # 回测页下挂删除按钮权限节点 | Attach the delete button permission node under the backtest page
    for page in children:  # 遍历页面节点 | Iterate over page nodes
        if page["route_path"] == "backtest":  # 命中回测页 | Match the backtest page
            page["_children"] = [_button("删除", f"{perm_prefix}:backtest:delete", 1, "删除回测记录")]  # 挂按钮节点 | Attach button node
            break  # 只需处理一次 | Process once
    return _directory(name, route_name, route_path, icon, order, description, children)  # 组装并返回市场目录节点 | Assemble and return the market directory node


# 账户管理菜单：五类账户共用同一套密钥表，按 market 隔离；页面复用 module_account/<key>/index
ACCOUNT_PAGE_SPECS = [  # 五个账户配置页面的规格：键、显示名、权限前缀、图标、描述 | Specs for the five account pages
    ("web3", "Web3", "module_quant", "ri:exchange-2-line", "Web3 账户密钥配置"),  # Web3 账户 | Web3 account
    ("binance", "币安", "module_quant", "ri:coin-line", "币安交易所密钥配置"),  # 币安账户 | Binance account
    ("astock", "A股", "module_quant_astock", "ri:stock-line", "A 股账户密钥配置（中泰 XTP）"),  # A 股账户 | A-share account
    ("stock", "股票", "module_quant_astock", "ri:stock-line", "股票账户密钥配置"),  # 股票账户 | Stock account
    ("futures", "期货", "module_quant_futures", "ri:bar-chart-box-line", "期货账户密钥配置（CTP）"),  # 期货账户 | Futures account
]  # 规格列表结束 | End of specs

ACCOUNT_MENU = _directory(  # 构造账户管理目录 | Build the account management directory
    "账户管理", "Account", "/account", "ri:bank-card-line", 7,  # 目录基础参数 | Directory base params
    "统一管理 Web3、币安、A股、股票、期货账户连接密钥",  # 目录描述 | Directory description
    [  # 五个子页面 | Five child pages
        _page(f"账户管理-{label}", f"{perm_prefix}:key:query", f"Account{key.title()}", key,  # 页面参数 | Page params
              f"module_account/{key}/index", icon, idx, desc)  # 组件路径、图标、排序、描述 | Component path, icon, order, description
        for idx, (key, label, perm_prefix, icon, desc) in enumerate(ACCOUNT_PAGE_SPECS, start=1)  # 枚举生成子页 | Derive pages
    ],  # 子页面列表结束 | End of child pages
)  # 账户管理目录构造结束 | End of account directory


# 行情菜单：AI 分析（自选股 + 研究对话）| Market menu: AI Analysis (watchlist + research chat)
MARKET_AI_PAGE = _page("行情-AI分析", "module_market:ai:query", "MarketAiAnalysis", "ai-analysis",  # AI 分析页：名称、权限、路由名、路径 | AI Analysis page: name, permission, route name, path
                       "module_market/ai-analysis/index", "ri:brain-line", 1, "自选股管理与 AI 研究分析")  # 组件、图标、排序、描述 | Component, icon, order, description
MARKET_AI_PAGE["_children"] = [  # AI 分析页下挂按钮级权限节点 | Attach button-level permission nodes under the AI Analysis page
    _button("添加自选股", "module_market:watchlist:create", 1, "添加自选股"),
    _button("删除自选股", "module_market:watchlist:delete", 2, "删除自选股"),
]  # 按钮节点结束 | End of button nodes

# AI API 密钥管理页：复用行情域 ai:query 权限，AI 分析页无密钥时引导至此 | AI API key page: reuse market ai:query permission, linked from AI analysis when no key
MARKET_AI_KEY_PAGE = _page("行情-AI API密钥管理", "module_market:ai:query", "MarketAiKey", "ai-key",  # 密钥管理页：名称、权限、路由名、路径 | Key page: name, permission, route name, path
                           "module_market/ai-key/index", "ri:key-2-line", 2, "管理 AI 模型 API 密钥（增删改查/激活/连通性测试）")  # 组件、图标、排序、描述 | Component, icon, order, description

# Web3 新闻子目录：行情 > Web3 > 三个新闻页（复用行情域 ai:query 权限）| Web3 news subdirectory under Market
MARKET_WEB3_NEWS_PAGES = [  # 三个新闻页规格：名称、路由名、路径、组件、图标、排序、描述 | Page specs: name, route name, path, component, icon, order, description
    ("行情-Web3新闻", "MarketWeb3News", "news", "module_market/web3/news/index", "ri:newspaper-line", 1, "Web3 行业新闻汇总（服务端 RSS 代理）"),
    ("行情-BTC新闻汇总", "MarketWeb3BtcNews", "btc-news", "module_market/web3/btc-news/index", "ri:bitcoin-line", 2, "比特币 BTC 新闻汇总"),
    ("行情-ETH新闻汇总", "MarketWeb3EthNews", "eth-news", "module_market/web3/eth-news/index", "ri:ethereum-line", 3, "以太坊 ETH 新闻汇总"),
]
MARKET_WEB3_DIRECTORY = _directory(  # 构造 web3 子目录 | Build the Web3 subdirectory
    "行情-Web3", "MarketWeb3", "web3", "ri:exchange-2-line", 3,  # 目录基础参数 | Directory base params
    "Web3 新闻：行业 / BTC / ETH 汇总",  # 目录描述 | Directory description
    [
        _page(name, "module_market:ai:query", route_name, route_path, component, icon, order, desc)
        for name, route_name, route_path, component, icon, order, desc in MARKET_WEB3_NEWS_PAGES
    ],
)

MARKET_MENU = _directory(  # 构造行情菜单树 | Build the Market menu tree
    "行情", "Market", "/market", "ri:line-chart-line", 6,  # 目录基础参数：名称、路由名、路径、图标、排序 | Directory base params: name, route name, path, icon, order
    "行情：自选股管理与 AI 研究分析",  # 目录描述 | Directory description
    [MARKET_AI_PAGE, MARKET_AI_KEY_PAGE, MARKET_WEB3_DIRECTORY],  # 子页面列表 | List of child pages
)  # 行情菜单树构造结束 | End of the Market menu tree


QUANT_MENU_TREE: list[dict] = [  # 量化与账户菜单树常量列表 | Constant list of quant and account menu trees
    ACCOUNT_MENU,  # 账户管理目录（置于量化菜单之前）| Account management directory (before quant menus)
    MARKET_MENU,  # 行情菜单树（AI 分析）| Market menu tree (AI Analysis)
    WEB3_MENU,  # web3-量化菜单树 | Web3 Quant menu tree
    _market_menu("量化-A股", "QuantAStock", "/quant-astock", "ri:stock-line", 9,  # A 股菜单：名称、路由名、路径、图标、排序 | A-share menu: name, route name, path, icon, order
                 "A 股量化：中泰 XTP 柜台适配（默认离线/模拟）", "QuantAStock", "module_quant_astock"),  # A 股菜单：描述、前缀、权限前缀 | A-share menu: description, prefix, permission prefix
    _market_menu("量化-期货", "QuantFutures", "/quant-futures", "ri:bar-chart-box-line", 10,  # 期货菜单：名称、路由名、路径、图标、排序 | Futures menu: name, route name, path, icon, order
                 "期货量化：CTP 柜台适配（默认离线/模拟）", "QuantFutures", "module_quant_futures"),  # 期货菜单：描述、前缀、权限前缀 | Futures menu: description, prefix, permission prefix
]  # 菜单树列表结束 | End of the menu tree list


async def _sync_menu_children(db: AsyncSession, parent: MenuModel, children: list[dict], counters: dict[str, int]) -> None:
    """递归同步某个父节点下的子菜单（页面与嵌套目录）。

    参数:
        db: 异步数据库会话。
        parent: 已落库的父菜单节点。
        children: 待同步的子节点规格列表（含 _children 内部键）。
        counters: created / skipped 计数字典，原地累加。

    返回:
        None。
    """
    for child in children:  # 遍历子节点 | Iterate child nodes
        child_buttons = child.get("_children", []) if child.get("type") != 1 else []  # 目录的 _children 是页面，不是按钮 | Directory children are pages, not buttons
        child_values = {k: v for k, v in child.items() if k != "_children"}  # 排除内部键 | Strip internal key
        child_existing = (
            await db.execute(
                select(MenuModel).where(
                    MenuModel.route_path == child["route_path"],
                    MenuModel.parent_id == parent.id,
                    MenuModel.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if child_existing:  # 已存在：同步关键字段 | Exists: sync key fields
            for field in ("component_path", "permission", "route_name", "title"):
                if child.get(field) is not None and getattr(child_existing, field, None) != child[field]:
                    setattr(child_existing, field, child[field])
            counters["skipped"] += 1
            page_node = child_existing
        else:  # 不存在：新建 | Missing: create
            page_node = MenuModel(**child_values, parent_id=parent.id)
            db.add(page_node)
            await db.flush()
            counters["created"] += 1

        # 嵌套目录：递归处理其下的页面 | Nested directory: recurse into its pages
        if child.get("type") == 1 and child.get("_children"):
            await _sync_menu_children(db, page_node, child["_children"], counters)

        # 页面下的按钮权限节点 | Button permissions under a page
        for button in child_buttons:
            button_existing = (
                await db.execute(
                    select(MenuModel).where(
                        MenuModel.permission == button["permission"],
                        MenuModel.parent_id == page_node.id,
                        MenuModel.is_deleted.is_(False),
                    )
                )
            ).scalar_one_or_none()
            if button_existing:
                counters["skipped"] += 1
                continue
            db.add(MenuModel(**button, parent_id=page_node.id))
            counters["created"] += 1


async def ensure_quant_menus(db: AsyncSession) -> dict[str, int]:
    """幂等补入量化与账户管理菜单树 | Idempotently add quant and account menu trees.

    用途 / Purpose: 把菜单树以幂等方式写入既有数据库，可重复执行 | Write the menu trees into an existing database idempotently, safe to re-run.

    参数 / Parameters:
        db: 异步数据库会话，用于查询与写入菜单 | The async database session used to query and write menus.

    返回 / Returns:
        包含 created 与 skipped 计数的字典 | A dict with created and skipped counts.

    流程 / Logic: 先软删除旧 /quant 目录及子项，再遍历菜单树，对目录与子页面存在则同步关键字段、缺失则创建，最后返回计数 | Soft-delete the legacy /quant directory and children, then iterate the menu trees syncing existing or creating missing directories and pages, and finally return counts.
    """
    created = 0  # 新建菜单计数器 | Counter for created menus
    skipped = 0  # 已存在跳过计数器 | Counter for skipped (already existing) menus

    # 清理旧的「量化」目录（route_path=/quant），避免与 web3-量化 重复 | Clean up the legacy Quant directory (route_path=/quant) to avoid duplication with web3 Quant
    legacy = (  # 查询旧的 /quant 未删除目录列表 | Query the list of non-deleted legacy /quant directories
        await db.execute(  # 执行查询 | Execute the query
            select(MenuModel).where(  # 构造菜单查询条件 | Build the menu query conditions
                MenuModel.route_path == "/quant",  # 匹配旧目录路径 | Match the legacy directory path
                MenuModel.is_deleted.is_(False),  # 仅未删除记录 | Only non-deleted records
            )  # 查询条件结束 | End of query conditions
        )  # 查询执行结束 | End of query execution
    ).scalars().all()  # 取回全部匹配行 | Retrieve all matching rows
    for node in legacy:  # 遍历每个旧目录节点 | Iterate over each legacy directory node
        node.is_deleted = True  # 软删除旧目录 | Soft-delete the legacy directory
        for child in (  # 查询该目录的未删除子项 | Query the non-deleted children of this directory
            await db.execute(  # 执行查询 | Execute the query
                select(MenuModel).where(  # 构造子项查询条件 | Build the child query conditions
                    MenuModel.parent_id == node.id,  # 匹配父节点 ID | Match the parent node ID
                    MenuModel.is_deleted.is_(False),  # 仅未删除记录 | Only non-deleted records
                )  # 查询条件结束 | End of query conditions
            )  # 查询执行结束 | End of query execution
        ).scalars().all():  # 取回全部匹配子行 | Retrieve all matching child rows
            child.is_deleted = True  # 软删除子菜单 | Soft-delete the child menu
    if legacy:  # 若存在旧目录需要处理 | If any legacy directory was processed
        await db.flush()  # 刷新会话使软删除生效 | Flush the session to apply the soft deletions

    counters = {"created": created, "skipped": skipped}  # 递归共享计数器 | Shared counters for recursion

    for node in QUANT_MENU_TREE:  # 遍历三套菜单树 | Iterate over the three menu trees
        children = node.get("_children", [])  # 取出子菜单列表，默认空列表 | Extract the child menu list, defaulting to empty
        payload = {k: v for k, v in node.items() if k != "_children"}  # 排除内部键 _children 得到入库字段 | Exclude the internal _children key to get persistence fields

        existing = (  # 按路由路径查询已存在的目录节点 | Query an existing directory node by route path
            await db.execute(  # 执行查询 | Execute the query
                select(MenuModel).where(  # 构造目录查询条件 | Build the directory query conditions
                    MenuModel.route_path == payload["route_path"],  # 匹配目录路由路径 | Match the directory route path
                    MenuModel.is_deleted.is_(False),  # 仅未删除记录 | Only non-deleted records
                )  # 查询条件结束 | End of query conditions
            )  # 查询执行结束 | End of query execution
        ).scalar_one_or_none()  # 取回至多一个结果 | Retrieve at most one result

        if existing:  # 若目录已存在 | If the directory already exists
            # 已存在也同步关键字段，修复早期版本写入的错误 component_path / permission | Sync key fields even when it exists, fixing wrong component_path / permission written by early versions
            for field in ("component_path", "permission", "route_name", "title", "redirect"):  # 遍历需要同步的关键字段 | Iterate over key fields to sync
                if payload.get(field) is not None and getattr(existing, field, None) != payload[field]:  # 仅当新值非空且与旧值不同时更新 | Update only when the new value is non-null and differs from the old one
                    setattr(existing, field, payload[field])  # 同步字段值到已存在记录 | Sync the field value onto the existing record
            skipped += 1  # 已存在计数加一 | Increment the skipped counter
            parent = existing  # 复用已存在目录作为父节点 | Reuse the existing directory as the parent
        else:  # 若目录不存在 | If the directory does not exist
            parent = MenuModel(**payload)  # 由字段构造新目录 ORM 对象 | Build a new directory ORM object from the fields
            db.add(parent)  # 将新目录加入会话 | Add the new directory to the session
            await db.flush()  # 刷新会话以获取主键 | Flush the session to obtain the primary key
            created += 1  # 新建计数加一 | Increment the created counter

        # 递归同步子页面与嵌套目录 | Recursively sync child pages and nested directories
        await _sync_menu_children(db, parent, children, counters)
        created, skipped = counters["created"], counters["skipped"]
        await db.flush()

    return {"created": created, "skipped": skipped}  # 返回新建与跳过计数 | Return the created and skipped counts


# ---------------------------------------------------------------------------
# 开发管理菜单重组：存量库幂等升级
# ---------------------------------------------------------------------------
# 目录迁移映射：旧顶层目录 → 平铺到开发管理（/dev）时的路径前缀。
# 页面的新路径规则：/dev/<旧目录前缀>/<原相对路径>，保证 cronjob/node 与 storage/node 不冲突。
_DEV_SOURCE_PATHS: dict[str, str] = {
    "/monitor": "",  # 监控管理自身升级为 /dev，原页面（online/server/cache）路径不变
    "/swagger": "swagger",
    "/generator": "generator",
    "/task": "task",
    "/ops": "ops",
}


async def migrate_dev_menus(db: AsyncSession) -> dict[str, int]:
    """存量库菜单重组：监控管理→开发管理，平铺四目录页面，账户管理改名。

    用途 / Purpose:
        种子数据「表已有数据则跳过」不会更新存量库的菜单结构。本函数按路径定位旧节点，
        幂等完成目录改名、页面 reparent + 路径重写、账户目录改名，可重复执行。

    参数 / Parameters:
        db (AsyncSession): 异步数据库会话 | Async database session.

    返回 / Returns:
        dict[str, int]: updated / skipped 计数 | Counts of updated and skipped nodes.

    流程 / Flow:
        1. /monitor 目录改名为「开发管理」并把 route_path 改为 /dev；
        2. 递归取出 /swagger /generator /task /ops 下的页面（type 2/4），
           把 parent_id 指向开发管理，route_path 改为 /dev/<前缀>/<原路径>；
           中间目录及其按钮随页面一同 reparent，避免残留孤儿节点；
        3. /account 目录及其子页改名为「量化账户密钥管理…」。
    """
    updated = 0  # 更新计数 | Updated counter
    skipped = 0  # 跳过计数 | Skipped counter

    async def _top(path: str) -> MenuModel | None:
        """按顶层路径查未删除目录 | Find a non-deleted top-level directory by path."""
        return (
            await db.execute(
                select(MenuModel).where(
                    MenuModel.route_path == path,
                    MenuModel.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()

    async def _children(parent_id: int) -> list[MenuModel]:
        """查某节点的未删除直接子节点 | List non-deleted direct children of a node."""
        return list(
            (
                await db.execute(
                    select(MenuModel).where(
                        MenuModel.parent_id == parent_id,
                        MenuModel.is_deleted.is_(False),
                    )
                )
            ).scalars().all()
        )

    # 1) 开发管理目录：旧的 /monitor 或已升级的 /dev
    dev = await _top("/dev") or await _top("/monitor")
    if dev is None:  # 全新库由种子提供，无需迁移 | Fresh DB already has the seed
        return {"updated": updated, "skipped": skipped}
    if dev.route_path != "/dev":  # 仅改名与路径，不动父级关系 | Rename directory and path
        dev.route_path = "/dev"
        dev.name = "开发管理"
        dev.title = "开发管理"
        dev.route_name = "Dev"
        dev.redirect = "/dev/online"
        updated += 1
    else:  # 已是新结构 | Already migrated
        skipped += 1

    # 2) 迁移其余四个顶层目录的页面到开发管理
    for old_path, prefix in _DEV_SOURCE_PATHS.items():
        if old_path == "/monitor":  # 监控页面本就在 dev 下，路径无需变化 | Monitor pages already under dev
            continue
        source = await _top(old_path)
        if source is None:  # 已迁移或不存在 | Already migrated or absent
            skipped += 1
            continue

        async def _move(node: MenuModel, path_prefix: str) -> None:
            """递归把页面挂到 dev 下并重写路径；目录节点仅改路径不挂 dev。"""
            nonlocal updated
            raw = str(node.route_path or "").lstrip("/")
            current = "/".join(part for part in (path_prefix, raw) if part)
            child_prefix = current
            if node.type in (2, 4):  # 页面/链接：挂到开发管理 | Page/link: reparent to dev
                node.parent_id = dev.id  # type: ignore[union-attr]
                node.route_path = current
                if node.redirect and str(node.redirect).startswith("/"):
                    node.redirect = "/dev/" + str(node.redirect).lstrip("/")
                updated += 1
            else:  # 中间目录：软删除（页面已 reparent，避免空目录残留）| Soft-delete intermediate directory
                node.is_deleted = True
            for child in await _children(node.id):
                await _move(child, child_prefix)

        await _move(source, prefix)
        source.is_deleted = True  # 旧顶层目录软删除 | Soft-delete the old top-level directory

    # 3) 账户目录改名
    account = await _top("/account")
    if account is not None:  # 存在则改名 | Rename when present
        if account.name != "量化账户密钥管理":  # 幂等：已是新名则跳过 | Idempotent skip
            account.name = "量化账户密钥管理"
            account.title = "量化账户密钥管理"
            account.description = "量化账户密钥管理，按市场区分五类密钥"
            updated += 1
            for child in await _children(account.id):
                old = str(child.name or "")
                if old.startswith("账户管理-"):  # 同步子页标题前缀 | Sync child title prefix
                    child.name = old.replace("账户管理-", "量化账户密钥管理-", 1)
                    child.title = child.name
                    updated += 1
        else:
            skipped += 1

    await db.flush()  # 刷新会话使变更生效 | Flush changes into the session
    return {"updated": updated, "skipped": skipped}
