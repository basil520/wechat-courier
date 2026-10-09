# 对象驱动工作区迁移验收

日期：2026-10-09。分支：main。产品版本：1.0.0。
唯一视觉基准：`prototypes/fuge-ui-redesign/workflow.html` 及其本地样式。
界面迁移已落地。按用户最新要求，不再执行全量测试；以下保留实际完成的结果，并明确未完成的系统缩放验收。

## 实施范围

- 使用正式 QML 与原控制器，三个工作区常驻。没有 WebView、模拟业务按钮或浏览器依赖。
- 侧栏 216/64px，品牌仅在标题栏展示，页面及编辑面保持不透明。
- 消息采用 228px 名单、最大 760px 中央编辑器、默认关闭的 336px 预览；附件预览、放大和文件打开沿用真实入口。
- 好友采用紧凑工具栏、区间浮层、完整八列表格、默认收起的申请内容和固定执行栏；保留提交确认、源行定位及风险标记。
- 联系人采用 228px 账号对象列表、右侧搜索与表格，数据来源按需展开。目录检测、管理员辅助读取、取消、四种格式及覆盖确认保留。
- 监控采用满宽队列与底部折叠步骤、日志。长清理错误有独立滚动区域，恢复和停止操作不会被挤出。
- 工作区内容宽度小于 1000px 时名单、账号与预览改为窗口内浮层。同一内容实例迁移，不销毁输入框、模型或工作区。
- Microsoft YaHei UI、14/12/20px 字号、36px 控件、40px 表格行及 4px 普通控件圆角。
- 毛玻璃范围 5–90%，滑块步进 5%，默认 72%；旧值 72、83 等不被吸附。只修改 `visual/glassOpacity` 的下限，整窗 opacity 保持 1。

Python 生产代码仅修改三处玻璃下限。RPC、发送及好友策略、联系人读取、安全日志、QSettings 键、OpenGL 与窗口恢复生命周期均未改变。没有自动提交、打包或推送。

## 行为与安全验证

- 真实控制器、临时 QSettings 与假 RPC 联测；实际鼠标、键盘和输入法事件用于验证编辑行为。
- 覆盖独立滚动、附件放大、中文菜单、区间选择、后缀、草稿、任务锁定、计时、暂停、倒计时、风险定位和未知结果不可重放。
- 新增收起后隐藏编辑器不收键盘输入、响应式变换不抢正文焦点、浮层遮罩位置、顺序 Escape 和跨工作区草稿保护回归。
- 好友第 8 条记录验证申请内容开合与窗口变换时不提前提交，保留光标、选区、撤销和 IME 预编辑；用户主动失焦和显式启动仍执行原提交规则。
- 联系人使用真实控制器和模拟读取结果；覆盖请求由原控制器信号交付，取消、任务互斥或开始读取后不可执行过期确认。
- 本轮不操作真实微信、不发送消息、不提交好友申请、不读取真实联系人。

## 已取得的证据

- 已执行的全量 Python 回归：1753 passed，1 skipped。该次运行期间有末尾焦点及布局修订，因此另做受影响范围的真实控制器回归：48 passed；新增实际 App 焦点用例包含在该次定向回归中。
- QML QuickTest：232 passed，0 failed。其后最终列宽与底栏尺寸通过好友专项回归及最新原生截图核查，没有再重跑整套测试。
- 布局矩阵复查：43 passed、3 failed；三项失败来自读取 QML 尚未完成布局的瞬间尺寸。验收脚本改为最多 3 秒的严格条件等待，不放宽边界、行宽和按钮断言；三个原失败用例随后全部通过。等待与边界工具回归 13 passed。按用户要求，没有再次执行完整矩阵。
- Python 编译与 `git diff --check` 已通过；Git 仅提示既有 CRLF 转换。
- 桌面优先恢复检查：120 次最小化、24 次隐藏恢复，6 个场景、深浅主题和玻璃开关；立即及静置后色彩检查通过，warnings 为 0。
- 窗口句柄重建后的表面、文字、品牌颜色保留率均为 1.0；OpenGL、Qt 6.11.1、opacity=1。捕获前没有调用 grabWindow、额外重绘或调整尺寸。
- 已记录并复核原生玻璃 5/45/72/90% 与不透明降级截图；低值更透明，正文与表格不受影响。参数校验、滑块与持久化专项回归 17 passed。
- 同虚构数据的 HTML 参考截图覆盖三种尺寸及深浅主题，Edge 无外部请求和脚本错误。

没有以虚构队列的显示验证代替真实发送、好友申请或联系人读取验收；这些业务操作本轮明确不执行。

## 截图与限制

- 正式 QML 与相同虚构数据检查 960×680、1320×880、1920×1080，侧栏两种状态及 QtScale 1/1.5/2；表头与行边界误差不超过 1 个逻辑像素，最小窗口好友表至少六条完整记录。
- 960×680 的实际桌面截图已覆盖深浅主题和两种侧栏状态。当前 Windows 实际缩放为 **125%（窗口 DPI 120）**。
- 1320×880 的桌面对照使用子进程 `QT_SCALE_FACTOR=0.8` 抵消本机 125%，让完整逻辑窗口可见；没有改动 Windows 全局设置，不能据此宣称真实 100% DPI 验收。
- QtScale 1/1.5/2 是布局模拟，不等于真实 Windows 100/150/200%。后者仍需在对应系统缩放下补验。
- 离屏软件渲染只用于布局与状态断言，其图标效果不能替代原生 OpenGL 截图。原生标题栏与玻璃是计划允许的 HTML 外壳差异。
- 严格对齐主要面板、编辑宽度、行高、页头和工具区；原生字体栅格化、业务提示和保留的安全操作不以逐像素截图相等作为门禁。

记录位于 `.artifacts/object-workspace/`：`pytest-final.txt`、`post-review-final.txt`、`quicktest-final3.txt`、`geometry-helpers-final.txt`、`geometry-helpers-final2.txt`、`geometry-rerun-final.txt`、`restore-final/report.json`、`glass-native/report.json`、`visual/html-reference/report.json`、`visual/native-minimum/report.json`、`visual/native-final/` 和 `visual/geometry-tests/`。失败的历史输出保留，不改写为通过。

## 正式界面截图

下列为正式 `qml/main.qml`、真实控制器与临时 QSettings 的桌面截图。数据全部虚构，未启动 Agent 或联系人读取进程；每个场景先捕获桌面，再捕获客户端。

- [浅色消息页](D:/wechat-courier/.artifacts/object-workspace/visual/native-final/light/message-desktop.png)
- [浅色好友页](D:/wechat-courier/.artifacts/object-workspace/visual/native-final/light/friend-desktop.png)
- [浅色联系人页](D:/wechat-courier/.artifacts/object-workspace/visual/native-final/light/contact-desktop.png)
- [深色消息页](D:/wechat-courier/.artifacts/object-workspace/visual/native-final/dark/message-desktop.png)
- [深色好友页](D:/wechat-courier/.artifacts/object-workspace/visual/native-final/dark/friend-desktop.png)
- [深色联系人页](D:/wechat-courier/.artifacts/object-workspace/visual/native-final/dark/contact-desktop.png)
- [任务监控](D:/wechat-courier/.artifacts/object-workspace/visual/native-final/light/friend-monitor-desktop.png)
- [设置](D:/wechat-courier/.artifacts/object-workspace/visual/native-final/light/settings-desktop.png)
