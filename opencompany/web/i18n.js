'use strict';
// Interface language. The Chinese wording in the code is the key, English is looked up here.
// Page text goes through tr(). Text written by the server (events, requests, errors) is stored in
// Chinese and goes through say(), so older projects read in English too. Drafts are never touched.
const I18N=(()=>{
const EN={
// Page
'项目记录':'Projects','高级':'Advanced','返回工作台':'Back to workspace','公司制度':'Company rules',
'章程随每次模型调用发送，流程只发给对应的任务。保存后对之后的调用生效。':'The charter goes with every model call. Each procedure goes only to matching tasks. Changes apply to later calls.',
'保存':'Save','今天想让团队做什么？':'What should the team work on today?','公司模板':'Company templates','移除模板':'Remove template',
'为我的手帐 App 招募第一批体验用户，写一条小红书招募帖。':'Write an X post inviting the first testers for my journaling app.',
'目标模板':'Example goals','＋ 添加模型':'+ Add model','使用本机模型':'Use a local model','添加资料':'Add material',
'GitHub 公开仓库':'Public GitHub repository','文件':'Files','选择文件或 zip':'Choose files or a zip','选择文件夹':'Choose a folder',
'也可以把文件拖到这里':'or drop files here','补充说明':'Notes','粘贴已有的说明、报告或笔记':'Paste existing docs, reports or notes',
'公司与团队设置':'Company and team settings','公司名称':'Company name','交付类型':'Deliverable','自动':'Auto','离线 Web 应用':'Offline web app',
'文档':'Document','第一个里程碑':'First milestone','可不填':'optional','现在先做哪一步':'What to do first','人数':'Team size',
'4 人':'4 people','5 人':'5 people','6 人':'6 people','7 人':'7 people','8 人':'8 people','9 人':'9 people',
'薪资预算 ($)':'Pay budget ($)','工作强度':'Effort','快速':'Instant','标准':'Medium','深入':'High','联网与沙箱':'Web and sandbox',
'成员可以联网查资料、在平台沙箱里运行代码。仅 OpenAI 和 Anthropic，薪资明显更高。':'Members can search the web and run code in the platform’s sandbox. OpenAI and Anthropic only. Pay is noticeably higher.',
'生成分工':'Plan the team','公司名称和项目目标':'Company name and project goal','薪资预算使用比例':'Share of the pay budget used',
'导出模板':'Export template','暂停':'Pause','继续':'Continue','选择恢复任务':'Choose a task to retry','重试失败任务':'Retry failed task',
'结束项目':'End project','新建项目':'New project','项目概览':'Project overview','待你决策':'Needs your decision','验收成果':'Accepted work',
'目标':'Goals','团队动态':'Team activity','团队':'Team','添加成员':'Add a member','角色名':'Role name','部门':'Department','模型':'Model',
'第一项任务':'First task','加入团队':'Add to team','添加 API':'Add an API','添加':'Add','任务依赖':'Task dependencies','项目笔记':'Project notes',
'运行记录':'Activity log','关闭':'Close','切换界面语言':'Switch interface language','决策流程':'Decision flow',
'切换语言会清空尚未提交的内容，继续？':'Switching language clears anything you have not submitted. Continue?',
// Labels
'运行中':'Running','已暂停':'Paused','等待决策':'Waiting for you','需要 API Key':'API key needed','已完成':'Done','失败':'Failed','待执行':'Queued',
'已取消':'Cancelled','已跳过':'Skipped','已结束':'Ended','待批':'Pending','已批准':'Approved','已拒绝':'Declined','已验收':'Accepted',
'待 CEO 判断':'For the CEO to judge','已替换':'Replaced','工作稿':'Working draft','验收':'Sign-off','分工':'Team plan','资料':'Material','简报':'Brief',
'方向':'Direction','设计':'Design','招聘':'Hire','薪资预算':'Pay budget','发布':'Publish','外部支出':'External spend','常规':'Standard','资深':'Senior',
'待命':'On standby','工作中':'Working','审核中':'Reviewing','等你决定':'Waiting for you','已预留':'Reserved','薪资待确认':'Charge unconfirmed',
'已结算':'Settled','已确认未扣费':'Confirmed not charged','产品':'Product','工程':'Engineering','测试':'QA','数据':'Data','法务':'Legal','财务':'Finance',
'市场':'Marketing','人事':'HR','运营':'Operations','小满手帐':'Dayleaf',
// Drafts and previews
'查看源码':'View source','下载项目 ZIP':'Download project ZIP','批注元素':'Annotate element','运行应用':'Run app','应用预览 v':'App preview v',
'取消选取':'Cancel selection','元素':'Element','运行出错，请退回修改':'The app reported an error. Please send it back.','请试用后验收':'Try it before signing off',
'正在加载…':'Loading…','重新运行':'Run again','本版 ':'This version ','　待确认 ':'　Unconfirmed ','前期工作':'Preparation','交付':'Delivery','审核':'Review',
'预留':'Reserved','调用次数':'Calls','复制文稿':'Copy draft','已复制':'Copied','已选中，请手动复制':'Selected. Copy it manually','请手动复制':'Please copy it manually',
'对比 v':'Compare v',' 与 v':' with v','正文未变':'The text did not change','批注选区':'Quote selection','原文':'Text','下载文稿':'Download draft',
'英文摘要':'Summary','仅含统计和薪资':'Counts and pay only','下载摘要':'Download summary','下一版想改什么？':'What should change in the next version?',
'这版文稿还想怎么改？':'What else should change in this draft?','下一版要求':'Request for the next version','下一版预算（美元）':'Budget for the next version (USD)',
'预算 $':'Budget $','查看分工':'Review the plan','基于这版继续':'Continue from this version','、':', ',' 已更改':' changed','　首处变化':'　first change','上一版全文':'Previous version in full',
// Decisions
'影响 ':'Affects ','执行预留 ':'Reserves ','预计 ':'About ','预留 ':'Reserves ',' 个岗位':' roles','拟执行　':'Plan　','（':' (','）首项任务预留薪资 ':') first task reserves ',
'金额 ':'Amount ','法务　':'Legal　','保留意见　':'Open objections　','仅记录决定，不会发帖、发布或付款。':'This only records your decision. Nothing is posted, published or paid.',
' 的验收标准':': acceptance criteria','基于 v':'Based on v',' 修改':'','沿用的产品决定':'Product decisions carried over','终审与隐私检查':'Final and privacy review',
'组队与协调':'Staffing and coordination',' 的开工模型':': starting model','每百万 tokens　读 $':'Per 1M tokens　input $',' / 写 $':' / output $','　薪资 $':'　pay $',
'预计后续薪资 ':'Estimated remaining pay ','　预算余额 ':'　Budget left ','交付离线 Web 应用和源码':'Delivers an offline web app with source','待核对':'Please check',
'审核意见':'Review notes','批注过长，请缩短选区或已有意见。':'That is too long. Shorten the selection or your comments.','想调整哪些岗位？':'Which roles would you change?',
'修改意见':'What should change','补充意见':'Comments','（仅记录）':' (recorded only)','入职简报':'Onboarding brief','确认开工':'Approve and start','重新分工':'Plan again',
'开始阅读':'Start reading','先不读':'Not now','采用简报':'Use this brief','不用简报':'Skip the brief','采用新方向':'Take the new direction','沿用原案':'Keep the original',
'采用新方案':'Use the new design','保留原设计':'Keep the design','批准增员':'Approve the hire','原团队继续':'Keep the current team','批准增加 ':'Add ','不增加':'Do not add',
'停止项目':'Stop the project','接受风险并继续':'Accept the risk','退回修改':'Send back','验收并完成':'Sign off','批准':'Approve','拒绝':'Decline',
'请先填写修改意见。':'Please say what should change first.','我的方案或补充意见':'Your own plan or comments','按我的方案':'Do it my way',
// Models
'官方定价':'Official pricing','接口地址 https://…/v1':'Endpoint https://…/v1','模型 ID':'Model ID','薪资：读 $ / 百万 tokens':'Input $ / 1M tokens',
'薪资：写 $ / 百万 tokens':'Output $ / 1M tokens','模型平台':'Model platform','选择模型':'Choose a model','薪资与隐私':'Pay and privacy','移除此模型':'Remove this model',
'薪资　读 $':'Pay　input $','　每百万 tokens':'　per 1M tokens','本机运行，无需密钥。':'Runs on this computer. No key needed.',
'密钥不落盘，材料发给所选平台。':'Keys are never written to disk. Your material goes to the platform you choose.','其他模型…':'Another model…','所选平台':'the chosen platform',
'留空复用首行密钥':'Blank reuses the first key','留空使用 ':'Blank uses ','可在公司模板里调整岗位。':'Adjust the roles in the company template.',
'负责人拟定分工，你确认后开工。':'The lead drafts the plan. Work starts after you approve it.','运营负责人':'Operations lead',
// Project
'项目目标':'Project goal','待批事项':'Pending requests','财务　':'Finance　',' 项待批':' pending','查看成果':'View result','重试法务审核':'Retry legal review','重试审核':'Retry review',
'重试任务':'Retry task','只读':'Read-only','离线示例':'Offline sample','等待结算':'Waiting for settlement','　预留 ':'　reserved ','可用 ':'Available ',
'继续开发 Web 应用':'Continue as a web app','按原目标开始新里程碑？保留原文档，重新生成分工。预算 ':'Start a new milestone with the same goal? The document is kept and the team is planned again. Budget ',
'请查看任务记录':'See the activity log','动态':'Activity','已付 ':'Paid ',' 的模型':': model','移除':'Remove','移除 ':'Remove ','？未完成的任务会改派给其他成员。':'? Unfinished tasks go to other members.',
'正在组队':'Building the team','任务':'Tasks','底稿':'Drafts','决策':'Decisions','薪资':'Pay','暂无任务':'No tasks yet','尚无文稿':'No drafts yet','该版本已替换':'Version replaced',
'采用 CEO 方案':'CEO’s own plan','决定':' decision','尚无决定':'No decisions yet','暂无笔记':'No notes yet','暂无记录':'Nothing yet','输入 ':'Input ',' / 输出 ':' / output ',
'平台未报用量，按估算  ':'usage estimated  ','工具 ':'Tools ','确认未扣费':'Confirm not charged',
'已在平台账单里核对，这次请求没有扣费？将释放预留 ':'Did you check the platform’s bill and find no charge for this request? This releases ','。':'.','还没有发过薪资':'No pay yet',
'请求失败':'Request failed','读取项目失败：':'Could not load the project: ','正在提交…':'Submitting…',
'简单短文只起草和核对，法务待命。':'Short copy is only drafted and checked. Legal stays on standby.','不自动返工，跳过法务终审。':'No automatic rework. Skips the final legal review.',
'最多返工 1 轮，法务终审。':'Up to 1 round of rework, then a legal review.','最多返工 2 轮，法务终审。':'Up to 2 rounds of rework, then a legal review.',
'产品发布':'Product launch','为手帐 App「日笺」写一条招募首批 30 位体验用户的小红书帖子，突出每天用一张照片记录心情。只写草稿。':'Write an X post recruiting the first 30 testers for Dayleaf, a journaling app where each day is one photo and a mood. Draft only.',
'写小说':'Short story','写一篇 800 字的悬疑短篇。主人公每天都会收到一张来自明天的车票，结尾要回收第一段的线索。':'Write an 800-word mystery. Every day the main character receives a train ticket dated tomorrow. The ending must pay off a clue from the first paragraph.',
'做推广':'Promotion','为一家社区咖啡店策划周末旧书交换会，交付活动流程和一封给老顾客的邀请邮件。':'Plan a weekend book swap for a neighborhood café. Deliver the event schedule and an invitation email to regulars.',
'做应用':'Build an app','开发一个离线可玩的石头剪刀布 App，能连续出招、计分和清零。':'Build an offline rock-paper-scissors app with repeated rounds, a scoreboard and a reset button.',
'搭网站':'Website','为独立摄影师写一个响应式作品集首页，交付可保存为 index.html 的完整代码，包含作品展示和联系方式。':'Build a responsive portfolio home page for an independent photographer, delivered as a complete index.html with a gallery and contact details.',
'市场调研':'Market research','比较纸质手帐与数字手帐的使用场景，列出三条待验证的用户需求和五个访谈问题。明确标注假设。':'Compare when people use paper and digital journals. List three user needs to validate and five interview questions. Mark every assumption.',
'替换已填写的目标？':'Replace the goal you typed?','薪资预算 $':'Pay budget $','切换到本机模型并清空第一行密钥？':'Switch to a local model and clear the first key?','请等待模型加载':'please wait for the models to load',
'请选择模型':'choose a model','请填写接口地址':'enter the endpoint','请填写 API Key':'enter the API key','第 ':'Model ',' 个模型，':': ','用「':'Review the plan with “','」查看分工？\n模型：':'”?\nModel: ',
'用 ':'Plan the team with ',' 生成分工？':'?','\n薪资预算 $':'\nPay budget $','\n其他模型：':'\nOther models: ',
'结束后将停止派发，保留已有成果。在途调用仍会结算。':'Ending the project stops new work and keeps existing results. Calls in flight are still settled.','旧请求可能已计费，预留金额仍会保留。':' The earlier request may have been charged, so its reservation stays.',
'重试「':'Retry “','」？':'”?','保留原稿。':' The draft is kept.','新请求可能产生费用。':' The new request may cost money.','删除':'Delete','永久删除「':'Permanently delete this record of “',
'」的这条记录？文稿、决定和费用明细都无法恢复。':'”? Its drafts, decisions and cost details cannot be recovered.','删除 ':'Delete ','暂无项目':'No projects yet',' 个文件  ':' files  ','  跳过 ':'  skipped ',' 个':'','清空':'Clear',
' · 待办 ':' · upcoming ','长期目标':'Long-term goal','刚结束的里程碑':'Milestone just finished','当前里程碑':'Current milestone','之后的里程碑':'Later milestone','＋ 资料':'+ Material','＋ 里程碑':'+ Milestone',
'下一个里程碑的薪资预算（美元）':'Pay budget for the next milestone (USD)','开始下一个里程碑':'Start the next milestone',' · 已修改':' · edited','恢复默认':'Restore default','正在保存…':'Saving…','已保存':'Saved',
'使用本机 Ollama':'Use local Ollama','读取平台列表失败：':'Could not load the platforms: ',
// Templates
'协作':'Support','Web 应用':'Web app','文稿':'Document',' 人 / ':' people / ','导入 JSON 文件':'Import a JSON file','模板最大 24 KB，请选择单个公司模板文件。':'Templates are at most 24 KB. Choose one company template file.',
'无法读取 JSON，请选择导出的公司模板。':'That is not valid JSON. Choose an exported company template.','确认公开内容':'Check what becomes public','示例目标':'Example goal','将保留你已经填写的目标。':'The goal you typed is kept.',
'运营负责人和法务随团队加入':'An operations lead and legal join every team','验收标准':'Acceptance criteria','只导出上方内容。请确认已去掉客户名称和私人信息。':'Only the content above is exported. Make sure client names and private details are gone.',
'返回修改':'Back to editing','下载模板':'Download template','模板库':'All templates','调整模板':'Edit template','使用团队':'Use this team','导出公司模板':'Export company template','调整公司模板':'Edit company template',
'写一个别人可以试用的公开例子':'Write a public example others can try','保留岗位和交接方式。请检查岗位名称，补充可公开的职责与验收标准。':'Roles and handoffs are kept. Check the role names and add duties and criteria you can share.',
'模板最多保留 7 个业务岗位，请移除多余岗位。':'Templates hold at most 7 roles. Please remove some.','模板名称':'Template name','示例目标（可选）':'Example goal (optional)','＋ 添加岗位':'+ Add role','岗位':'Role','职责':'Duty',
'预览公开内容':'Preview public content','预览团队':'Preview team','取消':'Cancel',
// Server: team and tasks
'组建公司并制定计划':'Build the team and plan','根据目标组队':'Staff the team for the goal','分配起草和核对岗位':'Assign a writer and a checker','沿用原团队':'Keep the same team',
'沿用已验收版本的作者和审核人':'The author and reviewer of the accepted version continue','原团队接手修改，等待 CEO 确认':'The same team takes the revision, waiting for the CEO','套用公司模板':'Apply company template',
'使用模板 {}':'Using template {0}','模板团队等待确认':'Template team waiting for approval','核对最终稿':'Check the final draft','法务审核':'Legal review','审核最终稿的隐私与合规':'Review the final draft for privacy and compliance',
'返工：{}':'Rework: {0}','复审：{}':'Re-review: {0}','落实：{}':'Carry out: {0}','答复 {}':'Reply to {0}','跟进 {}':'Follow up on {0}','落实 CEO 方案':'Carry out the CEO’s plan','新员工的首项工作':'First task of the new hire',
'修改文稿':'Revise the draft','更新应用':'Update the app','核对改动':'Check the changes','以上一版验收成果为基础，落实本次修改，保留未要求改变的功能或内容。':'Start from the accepted version, make this change and keep everything else.',
'核对本次修改要求，检查是否破坏原有成果。':'Check the requested change and that nothing else broke.','读资料 {}/{}':'Read material {0}/{1}','写入职简报':'Write the onboarding brief','{}提供意见':'{0}: input',
'按岗位职责提供交付所需的具体材料。':'Provide the material the deliverable needs, within this role.','交付 Web 应用':'Deliver the web app','交付文稿':'Deliver the draft','交付可运行的 Web 应用':'Deliver a working web app',
'按当前目标与 CEO 决定实现完整离线 Web 应用，交付可运行源码。':'Build the complete offline web app for the current goal and the CEO’s decisions, with runnable source.','结合团队意见和当前目标交付完整成果。':'Combine the team’s input and the goal into the finished work.',
'独立审核':'Independent review','对照目标与验收标准逐项核对成果。':'Check the work against the goal and the criteria, item by item.','直接交稿':'Write the draft','核对原意、事实和格式，只指出具体错误。':'Check meaning, facts and format. Report concrete errors only.',
'结合答复更新交接要点，注明对下游工作的影响。':'Update the handoff notes with the reply and note what it changes downstream.','对照退回稿和新稿，逐条说明 CEO 意见落实情况和遗留问题。':'Compare the returned and new drafts and report on each CEO comment.',
'逐项核对原始目标、CEO 决定和交付标准。缺项、矛盾或虚构执行结果须退回。':'Check the goal, the CEO’s decisions and the criteria item by item. Return gaps, contradictions and invented results.',
// Server: requests
'这 {} 人这样分工，可以吗？':'Is this plan for {0} people all right?','先读一遍你给的资料？':'Read the material you provided first?','这份入职简报准确吗？':'Is this onboarding brief accurate?',
'收到 {} 个文件，约 {} 字。读完需要 {} 次模型调用，财务估算薪资 {}。':'Received {0} files, about {1} characters. Reading them takes {2} model calls. Finance estimates {3} in pay.',
'资料太多，这次先读文档和靠前的 {} 个文件，其余 {} 个不读。':'That is a lot of material. This time documents and the first {0} files are read, the other {1} are not.','已从本次导入排除 {} 个疑似含密钥的文件，无需删除源码。':'Left out {0} files that may contain keys. Your source is untouched.',
'已跳过：{}。':'Skipped: {0}.','{} {} 个':'{0} ({1})','依赖或生成文件':'dependencies or generated files','可能含密钥':'may contain keys','超过 200 KB':'over 200 KB','不是文本':'not text','超出总量上限':'over the total limit','无法解压':'could not be unzipped',
'法务发现{}。阅读时会原文发送给模型平台。':'Legal found {0}. Reading sends it to the model platform as is.','目标里有疑似个人信息':'The goal may contain personal data','法务发现{}。继续则原文发送给模型平台。':'Legal found {0}. Continuing sends it to the model platform as is.',
'{} {} 处':'{0} ×{1}','身份证号':'ID number','邮箱':'email address','手机号':'phone number','长数字串':'long number','计划超出薪资预算':'The plan exceeds the pay budget',
'财务估算后续薪资还需 {}，可用 {}。批准则追加 {}。{}':'Finance estimates {0} in remaining pay with {1} available. Approving adds {2}. {3}','不批准则资深岗位改用常规模型。':'Otherwise senior roles move to the standard model.','不批准则照常执行，不够时再请示。':'Otherwise work goes on and finance asks again when money runs out.',
'追加薪资预算':'Add to the pay budget','{}开工前要预留薪资，现有预算不够。':'{0} needs pay reserved before it starts, and the budget is short.','按价格分配模型':'Models assigned by price','资深岗位改用常规模型':'Senior roles moved to the standard model',
'人事与财务：{}。':'HR and finance: {0}.','超出编制':'over headcount','申请资深模型':'asks for a senior model','超出薪资预算':'over the pay budget','任务数已满':'task limit reached','审批记录已满':'decision log is full',
'法务提请 CEO 决定':'Legal asks the CEO to decide','验收应用':'Sign off the app','验收最终稿':'Sign off the final draft','未采用该提议':'Proposal not adopted',
// Server: activity
'已收到 CEO 目标':'Received the CEO’s goal','CEO 调整了当前里程碑，之后的任务按新目标执行':'The CEO changed the milestone. Later tasks follow the new goal','CEO 更新了公司制度':'The CEO updated the company rules','CEO 追加了 {} 份资料':'The CEO added {0} documents',
'已从本次导入排除 {} 个疑似含密钥的文件':'Left out {0} files that may contain keys','复查时排除 {} 个疑似含密钥的文件':'A second check left out {0} files that may contain keys','已添加 API {}':'Added API {0}','{} 改用 {}':'{0} now uses {1}','{} 已离开，{} 项未完成任务已改派':'{0} left. {1} unfinished tasks were reassigned',
'{} 中断，费用继续保留，不自动重跑。':'{0} was interrupted. Its reservation stays and it is not rerun automatically.','CEO 授权重试「{}」，保留原费用记录':'The CEO approved a retry of “{0}”. Earlier costs stay on record','等待在途调用结算':'Waiting for calls in flight to settle',
'已暂停派新任务，在途请求仍会结算。':'Paused. Requests in flight are still settled.','已恢复派发':'Resumed','CEO 已结束项目':'The CEO ended the project','负责人重新安排分工':'The lead is planning again','CEO 已验收最终稿':'The CEO signed off the final draft',
'批准：{}':'Approved: {0}','拒绝：{}':'Declined: {0}','财务：{}':'Finance: {0}','人事：{}':'HR: {0}','法务：{}':'Legal: {0}','{} → {}':'{0} → {1}','前置工作未完成':'An earlier task is not finished','预算不足且审批数量已达上限':'The budget is short and the approval limit is reached',
'「{}」未完成。{}':'“{0}” was not finished. {1}','项目未通过验收，请检查任务与费用记录':'The project did not reach sign-off. Check the tasks and pay records','平台未确认结果，可能已计费。保留预留金额，等待你决定是否重试。':'The platform did not confirm the result and may have charged for it. The reservation stays until you decide whether to retry.',
'工具调用使这项任务超出预留 {} 微美元':'Tool calls took this task {0} microdollars over its reservation','返回用量超出预留，已停止后续模型调用。':'Reported usage exceeded the reservation. Further model calls are stopped.','缺少 {}':'{0} is missing',
'输出达到上限（{} tokens）被截断':'the output was cut off at the limit ({0} tokens)','回复不可用（{}），自动再试一次':'The reply could not be used ({0}). Trying once more','模型返回的内容不符合要求：{}。已自动重试过一次，可以把任务写得更具体，或换一个模型后重试。':'The model’s reply did not meet the requirements: {0}. It was retried once. Make the task more specific or retry with another model.',
'{} 不接受这个 API Key，请重新填写后继续。{}':'{0} did not accept this API key. Enter it again to continue. {1}','CEO 确认未扣费，释放预留 {}':'The CEO confirmed no charge. Released {0}','{}。{} 秒后自动再试（第 {} 次）':'{0}. Trying again in {1} seconds (attempt {2})',
'已结算超时请求的实际费用，未采用迟到结果。':'Settled the actual cost of a timed-out request. Its late result was not used.','内部错误（{}: {}），这项任务可以重试。':'Internal error ({0}: {1}). This task can be retried.','内部错误（{}: {}），项目已暂停。':'Internal error ({0}: {1}). The project is paused.',
'等了 {} 分钟，模型平台没有回应。已停止等待，可以重试。这次请求可能仍会计费，预留金额先保留。':'No answer from the model platform after {0} minutes. Stopped waiting. You can retry. This request may still be charged, so its reservation stays.','{}已等待模型平台 {} 分钟，最多再等 {} 分钟':'{0} has waited {1} minutes for the platform and will wait up to {2} more',
'前序成果较长，交给{}时已截短':'Earlier work was long and was shortened for {0}','已安排相同工作，跳过重复请求：{}':'Skipped a duplicate request: {0}','本轮不再追加工作，保留现有成果：{}':'No more work is added this round. Kept the current result: {0}','{}不再返工，带着审核人的保留意见继续':'{0} goes ahead with the reviewer’s objections attached',
'{}需要修改':'{0} needs changes','无法执行该目标':'This goal cannot be carried out','分工人数不符。需要 {} 个业务岗位，可让负责人重试。':'Wrong team size. The plan needs {0} working roles. Ask the lead to try again.','创建 {} 人团队':'Created a team of {0}','改用完整分工与法务终审':'Switched to a full plan with legal review',
'任务上限不足以安排最终审核':'The task limit leaves no room for the final review','任务数已满，无法完成法务审核':'The task limit leaves no room for the legal review','作者只提交了首句替换，后文沿用验收稿':'The author replaced only the first sentence. The rest is the accepted draft','忽略无效项目笔记':'Ignored an invalid project note',
'审核人没有给出明确结论，意见随稿交给 CEO':'The reviewer gave no clear verdict. The notes go to the CEO with the draft','忽略无效任务或审批提议，保留产物。':'Ignored an invalid proposal and kept the work.',
// Server: platform answers
'平台拒绝了请求（{}）':'The platform refused the request ({0})','平台拒绝了请求（{}）：{}':'The platform refused the request ({0}): {1}','无法连接模型平台（{}）':'Could not reach the model platform ({0})','平台没有给出完整回复（{}）':'The platform did not return a complete reply ({0})',
'模型的回复是空的':'the reply was empty','模型没有按约定的 JSON 格式回复，已把全文当作成果':'the reply was not the agreed JSON, so its full text became the work','输入超过这位成员单项任务的上限':'The input is over this member’s limit for one task','无有效结果':'no usable result',
'阿里云百炼 Qwen':'Alibaba Cloud Qwen','智谱 Z.ai':'Z.ai','Ollama（本机）':'Ollama (local)','自定义（OpenAI 兼容）':'Custom (OpenAI-compatible)',
// Server: local draft checks
'符合　{}':'Met　{0}','不符　{}':'Not met　{0}','待核对　{}':'Please check　{0}','审核意见　{}':'Review notes　{0}','待 CEO 判断　{}　{}':'For the CEO to judge　{0}　{1}','已落实　{}　{}　{}':'Done　{0}　{1}　{2}','未解决　{}　{}　{}':'Unresolved　{0}　{1}　{2}',
'链接 {}':'Link {0}','要求 {}，实际 {}':'Expected {0}, found {1}','缺少链接':'no link','{}，实际 {} {}':'{0}, actual {1} {2}','词':'words','字符':'characters','原文「{}」':'Quoted text “{0}”','首句以问号结尾':'The first sentence ends with a question mark','保留原链接 {}':'Keeps the link {0}',
'首句之后':'After the first sentence','第二句':'The second sentence','首句之后逐字符一致':'Everything after the first sentence is identical','第二句逐字符一致':'The second sentence is identical','原稿未识别到第二句，需人工核对':'No second sentence was found in the original. Please check',
'{}第 {} 个字符起有变化，原文 {}，新稿 {}':'{0}: changes from character {1}. Before {2}, after {3}','{} → {} 字符　{}':'{0} → {1} characters　{2}','开头未变「{}」':'Opening unchanged “{0}”','开头「{}」→「{}」':'Opening “{0}” → “{1}”',
'审核人未给出可核对的改动和遗留问题':'the reviewer named no change or open issue that can be checked','增加 {} 个字符，是否足够请确认':'{0} characters longer. Please confirm that is enough','篇幅未增加':'not any longer','审核人未说明新开头如何吸引读者':'the reviewer did not say how the new opening draws readers in',
'开头没有变化':'the opening did not change','审核人建议返工，已通过原文保留检查，请 CEO 确认。':'The reviewer suggests rework, but the unchanged parts passed the check. Please decide.','复审仅收到两版节选，全文待 CEO 核对':'The re-review saw only excerpts of both versions. Please check the full text',
'相邻句重复「{}」':'Adjacent sentences repeat “{0}”','请确认限制的依据「{}」':'Please confirm the basis for this restriction “{0}”','审核人未说明通过依据。':'The reviewer gave no reason for passing it.','审核人仅复述了文稿，未给出独立判断。':'The reviewer only repeated the draft and gave no independent judgment.',
// Server: rules
'公司章程':'Company charter','组队与分工':'Staffing and planning','执行任务':'Doing the work','汇总交付':'Final delivery',
// Server: errors
'请求格式无效':'Invalid request','只接受本机同源请求':'Only requests from this page are accepted','未找到这家公司':'Company not found','公司名称限 48 个字符':'Company names are limited to 48 characters','没有可调整的目标':'There is no goal to change','最多保留 20 个待办里程碑':'At most 20 upcoming milestones',
'当前里程碑已结束':'This milestone has ended','当前里程碑还在进行':'This milestone is still in progress','请填写修改要求，交付类型沿用上版':'Say what should change. The deliverable type stays the same','请先写下一个里程碑':'Write the next milestone first','未知的 API 连接':'Unknown API connection',
'请输入该平台的 API Key':'Enter the API key for this platform','请先结束项目，再删除记录':'End the project before deleting its record','项目不存在或已删除':'This project does not exist or was deleted','项目已切换，请刷新':'The project changed. Please refresh','每份流程最多 {} 字':'Each procedure is limited to {0} characters',
'请选择自动或精简团队':'Choose an automatic or lean team','请选择工作强度':'Choose an effort level','无效设置':'Invalid setting','请选择 4–9 人，精简模式最多 5 人':'Choose 4–9 people, or at most 5 for a lean team','请把每个模型和密钥放在同一行':'Put each model and its key on the same row','请选择 1–8 个模型':'Choose 1–8 models',
'第 {} 个模型配置无效':'Model {0} has an invalid configuration','第 {} 个模型，{}':'Model {0}: {1}','团队人数与模板不符':'The team size does not match the template','交付类型与模板不符':'The deliverable does not match the template','请先完成当前项目':'Finish the current project first','没有可控制的项目':'There is no active project',
'项目已恢复或重试已失效':'The project has resumed or this retry has expired','这次重试已失效，请刷新':'This retry has expired. Please refresh','请指定要恢复的任务':'Choose the task to retry','该项目不能重试':'This project cannot be retried','请输入 API Key':'Enter the API key','服务已重启，请重新输入 API Key':'The server restarted. Enter the API key again',
'未知操作':'Unknown action','审批数量已达上限':'The approval limit is reached','已达到项目任务上限':'The task limit is reached','请选择批准或拒绝':'Choose approve or decline','没有待处理的项目':'There is no project waiting for a decision','审批不存在或已处理':'This request does not exist or was already decided',
'自定方案仅适用于方向或设计，请填写具体要求':'Your own plan works for direction or design requests. Please describe it','示例采用固定分工':'The sample uses a fixed plan','请告诉负责人怎样调整分工':'Tell the lead how to change the plan','已达到审批上限':'The approval limit is reached','请先在预览中检查当前版本，再确认验收':'Check this version in the preview before signing off',
'请写下需要修改的内容':'Say what should change','已达到项目上限，请下载现有成果':'The project limit is reached. Please download the current result','项目预算不能超过 $100':'A project budget cannot exceed $100','当前决定没有可调整的后续任务':'No later task depends on this decision','这笔费用已处理，请刷新':'This charge was already handled. Please refresh',
'当前项目不能添加 API':'APIs cannot be added to this project now','每个项目最多 8 个 API':'At most 8 APIs per project','分工已变更，请刷新':'The plan changed. Please refresh','无效岗位或模型':'Invalid role or model','当前项目不能调整团队':'The team cannot be changed now','精简团队只使用常规模型':'A lean team uses standard models only',
'汇总已开始，不能再加成员':'The final draft has started, so no one can join','已达到成员或任务上限':'The member or task limit is reached','成员不存在或正在工作':'This member does not exist or is working','没有其他成员可以接手审核':'No one else can take over the review','公司已达到 100 人上限':'The company has reached 100 people',
'只能继续当前已验收的版本，请刷新项目':'Only the current accepted version can be continued. Please refresh','找不到已验收的成果':'The accepted work was not found','原作者或审核人已离开，请重新分工':'The author or reviewer has left. Please plan again','请选择交付类型':'Choose a deliverable type',
'无法下载 {}/{}，请确认它是公开仓库':'Could not download {0}/{1}. Check that it is a public repository','{}/{} 超过 30 MB，请改为上传需要的文件':'{0}/{1} is over 30 MB. Upload the files you need instead','一次最多 {} 个文件':'At most {0} files at a time','资料格式无效':'Invalid material',
'请填写 GitHub 公开仓库的地址，例如 https://github.com/owner/repo':'Enter the address of a public GitHub repository, such as https://github.com/owner/repo','{} 里有疑似密钥。请从本次导入排除该文件，无需删除源码。':'{0} may contain a key. Leave it out of this import. Your source can stay as it is.','阅读前复查发现疑似密钥，已阻止发送该批资料':'A check before reading found a possible key. This material was not sent',
'请先新建公司':'Create a company first','没有可读的文本资料':'There is no readable text','请输入每百万 tokens 的美元价格，最多两位小数':'Enter the USD price per 1M tokens with at most two decimals','未知平台':'Unknown platform','模型不属于所选平台':'This model does not belong to the platform','请填写模型 ID':'enter the model ID',
'接口地址须为 https，或本机的 http 地址':'The endpoint must use https, or http on this computer','请选择 OpenCompany v1 公司模板':'Choose an OpenCompany v1 company template','模板字段不完整或含有额外设置':'The template has missing or extra fields','模板交付类型应为文稿或 Web 应用':'A template delivers a document or a web app','模板文字为空、含隐藏字符或超过 {} 字':'Template text is empty, has hidden characters or is over {0} characters',
'模板需要 2–7 个业务岗位，负责人和法务自动加入':'A template needs 2–7 working roles. The lead and legal join automatically','模板岗位或部门无效':'Invalid role or department in the template','请指定一位交付人和另一位审核人':'Name one person for delivery and another for review','团队分工确定后即可导出':'You can export once the team plan is set',
'无效文本':'Text is empty or too long','无效 ID':'Invalid ID','请输入美元预算（最多六位小数）':'Enter a USD budget with at most six decimals','预算必须大于 $0 且不超过 $100':'The budget must be above $0 and at most $100','还没有填 API Key':'the API key is missing','API Key 长度不对，收到 {} 个字符。请重新粘贴':'the API key has the wrong length ({0} characters). Paste it again',
'API Key 里有空格、中文或其他不能用的字符（共 {} 个字符）。请重新粘贴':'the API key contains spaces or characters that cannot be used ({0} characters). Paste it again','无效部门或员工级别':'Invalid department or level','请勿在目标或意见中填写密钥':'Do not put keys in goals or comments',
// Server: why a model's reply was not accepted
'协作请求已达上限或收件人无效':'collaboration limit reached or invalid recipient','无效提议':'invalid proposal','未知员工':'unknown member','跟进任务不再派生新任务':'follow-up tasks cannot create more tasks','无效审批类型':'invalid request type','精简团队只接受常规员工':'a lean team takes standard members only','请使用 USD':'use USD',
'自动组队最多 4 个业务岗位，请合并相近职责':'an automatic team has at most 4 working roles. Merge similar ones','交付与上一版完全相同，请落实修改并返回完整成果':'the delivery is identical to the last version','首批员工数量不合规':'invalid number of first hires','负责人应安排 {} 个业务岗位':'the lead should plan {0} working roles','任务数量不合规':'invalid number of tasks','重复的员工':'duplicate member',
'无效依赖或任务':'invalid dependency or task','审核须由不同员工执行':'reviews need a different member','计划必须包含交接，且所有员工都有任务':'the plan needs handoffs and a task for everyone','计划必须以有输入的汇总交付任务结束':'the plan must end with a final delivery that has input','每份材料只指定一位审核人':'each piece of work has one reviewer',
'网页不能嵌入其他页面、修改安全策略或自动跳转':'the page may not embed other pages, change the security policy or redirect','请移除外部链接和资源。style.css 和 app.js 由系统自动载入':'remove external links and resources. style.css and app.js load automatically','必须交付 files.index.html，可另附 style.css 和 app.js':'files.index.html is required. style.css and app.js are optional',
'请精简应用源码至 32000 字符以内':'keep the app source under 32000 characters','源码包含空字符':'the source contains null characters','没有完整的 index.html。请返回可直接运行的 HTML 源码，不能交计划或报告':'there is no complete index.html. Return runnable HTML, not a plan or report','独立 CSS 或 JS 文件不能含结束标签':'separate CSS or JS files may not contain closing tags',
'HTML 缺少 body 或脚本未闭合':'the HTML has no body or an unclosed script','交互应用缺少 JavaScript，请实现核心操作':'the interactive app has no JavaScript for its main actions','请在 index.html 包含完整的 head':'index.html needs a complete head',
// Token limits in Advanced settings and truncation recovery
'模型额度':'Model limits','最大总 tokens':'Maximum total tokens','最大输出 tokens':'Maximum output tokens','默认':'Default',
'输入 + 输出，每项任务':'Input + output, per task','包含模型思考 tokens':'Includes model thinking tokens',
'最大总 tokens 无上限':'No cap on total tokens','最大输出无上限':'No cap on output tokens','保存额度':'Save limits',
'单项任务可用的最大 tokens。留空沿用默认；设为无上限后由模型平台自己决定，仍按实际用量计入薪资预算，并保留预留估算。':'Maximum tokens one task may use. Leave blank for the default. Unlimited lets the platform decide; actual usage still counts against the pay budget, and a reservation is kept.',
'留空沿用默认':'Blank uses the default','默认 常规 ':'Default standard ',' / 资深 ':' / senior ','输出被截断':'Output cut off','思考 ':'Thinking ',
'请输入整数 tokens，或勾选无上限':'Enter a whole number of tokens, or tick unlimited',
'{}须为整数，或设为无上限':'{0} must be a whole number, or unlimited',
'{}须为 {}–{} 的整数，或设为无上限':'{0} must be a whole number from {1} to {2}, or unlimited',
'无效的额度设置':'Invalid token limit settings','最大输出 tokens 不能超过最大总 tokens':'Maximum output tokens cannot exceed maximum total tokens',
'CEO 更新了模型 token 额度':'The CEO updated model token limits',
'工具调用':'Tool calls','无上限额度':'Usage with unlimited limits','平台上限':'platform limit',
'{}使这项任务超出预留 {} 微美元':'{0} raised this task {1} microdollars over its reservation',
'输出达到上限（{}）被截断（{}）':'Output hit the limit ({0}) and was cut off ({1})',
'模型 {}':'Model {0}','实际输出 {} tokens':'Actual output {0} tokens','其中思考 {} tokens':'Including {0} thinking tokens',
'模型返回的内容不符合要求：{}。{}':'The model’s reply did not meet the requirements: {0}. {1}',
'输出达到上限（{} tokens）被截断，已把这项任务的输出额度提高到 {} tokens 后重试（第 {} 次）':'Output hit the limit ({0} tokens) and was cut off. Retrying with this task’s output budget raised to {1} tokens (attempt {2})',
'上次输出达到上限（{} tokens）被截断，这次输出额度已提高到 {} tokens。请直接返回完整的 JSON 对象，减少不必要的思考。':'The previous output hit the limit ({0} tokens) and was cut off. This attempt has {1} output tokens. Return the complete JSON object directly and think less.',
'已自动重试 {} 次；可在「高级」里调高最大总 tokens 或最大输出（也可设为无上限），或换一个模型后重试。':'Retried automatically {0} time(s). Raise the maximum total or output tokens in Advanced (either can be unlimited), or retry with another model.',
};
const root=document.documentElement;
const saved=root?.getAttribute?.('data-lang');
const lang=['zh','en'].includes(saved)?saved:/^zh/i.test(globalThis.navigator?.language||'zh')?'zh':'en';
const tr=text=>lang==='en'&&Object.hasOwn(EN,text)?EN[text]:text;
// '{}需要修改' becomes a pattern. The wording with the most fixed characters is tried first.
const patterns=Object.keys(EN).filter(k=>k.includes('{}')).map(k=>({
  size:k.replaceAll('{}','').length,
  test:new RegExp('^'+k.split('{}').map(x=>x.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('([\\s\\S]*?)')+'$'),
  text:EN[k]
})).sort((a,b)=>b.size-a.size);
function one(text){
  if(Object.hasOwn(EN,text))return EN[text];
  if(text.includes('、')){  // A list of known reasons or titles, never free text that happens to have commas.
    const parts=text.split('、'), done=parts.map(one);
    if(done.every((d,i)=>d!==parts[i]))return done.join(', ');
  }
  for(const p of patterns){
    const found=text.match(p.test);
    if(found)return p.text.replace(/\{(\d)\}/g,(_,n)=>one(found[+n+1])).trimEnd();
  }
  return text;
}
const CJK=/[\u4e00-\u9fff]/;
function say(text){
  if(lang!=='en'||typeof text!=='string'||!CJK.test(text)&&!text.includes('　'))return text;
  // Notes are composed line by line. Only an error that quotes several lines needs a second look.
  const lines=text.split('\n').map(one).join('\n');
  return lines!==text?lines:one(text);
}
// Messages between members are written by models. Everything else in the log is ours.
const FREE=new Set(['question','reply','apply','report','progress']);
function localize(s){
  if(lang!=='en'||!s?.run)return s;
  const fix=(row,...fields)=>{for(const f of fields)if(row[f])row[f]=say(row[f]);};
  const reviews=new Set(s.tasks.filter(t=>t.review||t.id==='plan').map(t=>t.id));
  for(const a of s.agents)fix(a,'name');
  for(const t of s.tasks)fix(t,'title','instruction');
  // A team request lists "name (model)  duties" line by line.
  for(const i of s.inbox)if(i.kind==='team'&&i.detail)
    i.detail=i.detail.replace(/^(.*?)( \([^\n]*?\)  )(.*)$/gm,(_,name,model,duty)=>say(name)+model+say(duty));
  for(const i of s.inbox)fix(i,...(i.kind==='brief'?['title']:['title','detail','instruction','legal','concerns']));
  for(const e of s.events)if(!FREE.has(e.kind))fix(e,'detail');
  for(const a of s.artifacts){
    fix(a,'title');
    if(reviews.has(a.task)||a.files)fix(a,'text');
    if(a.changes)a.changes=a.changes.map(say);
    if(a.excerpts)a.excerpts=Object.fromEntries(Object.entries(a.excerpts).map(([k,v])=>[say(k),v]));
  }
  return s;
}
if(root&&lang==='en')root.lang='en';
if(lang==='en'&&document.createTreeWalker){
  const walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  while(walk.nextNode()){
    const node=walk.currentNode, text=node.data.trim();
    if(text)node.data=node.data.replace(text,()=>tr(text));
  }
  for(const node of document.body.querySelectorAll('[placeholder],[title],[aria-label]'))
    for(const name of ['placeholder','title','aria-label'])
      if(node.hasAttribute(name))node.setAttribute(name,tr(node.getAttribute(name)));
}
return {lang,tr,say,localize,EN};
})();
globalThis.I18N=I18N;
