ASEngine使用指南
 
本文档介绍ASEngine项目的使用。
 
一、服务地址
 
- ASEngine平台：http://asengine.cn:4173/
- 用于客户端访问的后台服务器：ws://asengine.cn:5000
 
二、项目介绍
 
ASEngine项目是一款旨在为开发者或设计师，提供快速设计多Agent系统（简称ASProject，即AgentsProject）的低代码平台。
 
- 用户可设计项目所需的大模型服务，包括所需Agent（prompts、tools）及Agent交互能力（文字、语音等）。
- 项目动机是实现设计与实现分离：用户只需设计ASProject结构，部署后在平台服务器运行，后续通过ws或平台client连接运行中的ASProject，即可按设计结构进行大模型交互。
- client与示例参考：https://github.com/OpelaCake/ASEngine-Client-py
 
三、使用流程
 
（一）注册
 
1. 注册目的：进入/flow流程编辑页面需先创建账号。
2. 注册操作：创建账号后会自动跳转至登录页面，点击页面右下角完成注册。
3. 注意事项：暂时Home、MyProject等页面暂无实现，无需操作。
 
（二）创建新项目
 
1. 页面路径：依次进入Home→My Projects→Flow Editor→Chat→Team→Profle。
2. 创建入口：在flow页面左上角点击加号按钮，即可创建新ASProject项目。
3. 编辑页面构成：ASProject编辑页面包含左侧inspector（暂时未实现）、中间项目流程主画布、右侧可拖拽Node到画布的区域。
 
示例：简单大模型打招呼项目
 
1. 拖拽Node：将Http In Node和Http Out Node拖拽进入画布，编辑两者的route为“test”。
2. 关键操作：必须对每一个Node进行命名，否则项目无法部署。
3. 配置AgentNode：修改AgentNode的Role和Prompt，并按示例图进行连线。
4. 保存与部署：点击左上角“Save”保存项目，再点击右上角“Deploy”部署项目。
 
（三）项目部署后使用（Chat页面）
 
1. 进入Chat页面，在左上角选择已部署的Project。
2. 选择MessageRoute：该路由代表聊天页面输入文本和输出文本的发送与接收路由。
3. 发送消息：以“打招呼”为例，发送“你好”，会收到类似“你好！很高兴见到你！”的回复（示例回复时间：2025/8/14 18:45:00）。
 
（四）在自有项目中使用ASProject（以ASEngine-Client-py为例）
 
1. 获取Websocket路由：在chat页面打开开发者工具，选择目标ASProject后，可查看并复制Websocket的url路由。
2. 配置示例代码（example.py）
- 替换命名空间：将复制的路由填入代码中“NAMESPACE”参数，示例代码如下：
```python
  
if __name__ == "__main__":
    # 服务器URL和命名空间
    SERVER_URL = 'http://10'  # 按实际服务器URL修改
    NAMESPACE = '/socket.io/623423e975a0d43fc5eaa40949eb33e468a49c15d9542f1aeb5267880a0156d6'  # 替换为复制的命名空间
    # 创建客户端
    client = ASEngineClient(SERVER_URL + NAMESPACE, NAMESPACE)
    # 注册路由和回调函数
    def text_message_handler(data):
        print(f"Custom handler received text: {data}")
    def voice_message_handler(data):
        print(f"Custom handler received voice: {data}")
    client.register_route('test', text_message_handler)
    client.register_route('audiotest', voice_message_handler)
    client.register_route("imagetest")  # 使用默认回调
    # 连接服务器
    if client.connect():
        # 后续逻辑
```
3. 运行代码并发送消息
- 运行命令：在终端执行 python .\example.py ，终端会提示路由注册成功及连接状态，示例如下：
plaintext
  
(base) PS F:\SelfWorks\_Research_Repository\ASEngine-PyClient\asengine-py-client> python .\example.py
Route 'test' registered successfully 
Route 'audiotest' registered successfully
Route 'imagetest' registered successfully 
Received response: {'data': "Connected to WebSocket!"}
Connected to server. SID: x80ZXVWp51LLwjRXAAAL 
Successfully connected to server 
请输入指令 
1. 'send_text 路由名 文本' 直接发送文本消息
2. 'send_voice 路由名' 打开麦克风并开始流式发送音频消息
3. 'send_image 路由名 文件路径' 发送图片消息
4. 'exit' 退出
 
- 发送文本示例：输入 send_text test 你好! ，终端会显示发送状态及接收的回复，示例如下：
plaintext
  
send_text test 你好! 
Sent text to route 'test': 你好! 
Received message on route 'test': {'data': "你好!很高兴见到你!", 'role': "assistant"} 
Custom handler received text: {'data': "你好!很高兴见到你!", 'role': 'assistant'}
 
 
四、主要Node说明
 
1. HttpNode
 
- 功能：将HttpInNode、HttpOutNode合在一起，一般可不用。
 
2. HttpInNode
 
- 功能：监听一个route，接受文本信息。
- 消息格式：所有上传发布的消息，格式为 "{'type':'text/audio/image','data':'utf-8text/pcm_data/ data:image/jpeg;base64,xxxxx '}" （语音还需包含sampleRate: 16000、timestamp: Date.now()，且pcm_data是纯二进制）。
 
3. HttpOutNode
 
- 功能：当被调用时，向一个route中发送文本信息。
 
4. HttpImageInNode
 
- 功能：监听一个route，接受图片信息（以base64编码）。
 
5. HttpAudioInNode
 
- 功能：监听一个route，接受录音数据（二进制pcm_data）。
- 关键属性：PulsePerSecond，代表接受多少秒的语音会调用flow_next。
- 输出：包含Cached audio clip和Last cached audio clip，主要使用Last cached audio clip（记录从上一次flow_next后，语音clip被取用到现在新存入的语音clip）。
 
6. STTNode
 
- 功能：取用AudioInNode的Last cached audio clip语音数据，进行一次ASR语音转文字。
- 特性：每转一次会flow_next一次，流式输出ASR结果；当ASR识别到句子停止时，会通过SentenceEnd输出。
 
7. MessageHistoryNode
 
- 功能：保存数据，可用作Agent的上下文记忆。
- 注意事项：若需识别图片，必须先将Image存入此节点，再连入Agent。
 
8. AgentNode
 
- 功能：执行时，调用大模型的Node。
 
9. AgentIfNode
 
- 功能：执行时，判断某个条件是否成立，会利用大模型进行判断。
 
10. ToolNode
 
- 功能：定义一个FunctionTool，需包含Function名称、描述、key（所需输入参数）。
 
11. ToolExecuteNode
 
- 功能：选择一个FunctionTool进行执行，仅在Agent输出调用function时才会执行。
- 特性：向指定route发送大模型决定的function调用的方法名和参数列表，并在超时时间内等待客户端返回function执行结果。