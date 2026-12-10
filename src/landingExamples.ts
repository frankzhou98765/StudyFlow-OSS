export type LandingExample = (typeof landingExamples)[number];

/** Illustrative public examples. They never read or modify a learner's workspace. */
export const landingExamples = [
  {
    id: 'python', label: '编程入门', title: 'Python 入门', icon: 'code', duration: '8 周', minutes: 45,
    basis: '零基础', mark: 'Py', mapLabels: ['基础', '应用', '项目'], adjustedMinutes: 25,
    adjustment: '先花 10 分钟了解 Python 的用途，再用 15 分钟运行第一行代码。复盘安排到下一次。',
    goal: '我想用 8 周入门 Python，零基础，每天可以学习 45 分钟。',
    outcome: '从第一行代码，到独立完成小项目',
    stages: [
      { weeks: '第 1—2 周', title: '打好基础，写出第一段程序', detail: '变量 · 条件判断 · 循环', status: '从这里开始' },
      { weeks: '第 3—5 周', title: '让代码解决具体问题', detail: '数据结构 · 函数 · 文件处理', status: '' },
      { weeks: '第 6—8 周', title: '做一个属于自己的小项目', detail: '综合练习 · 调试 · 项目复盘', status: '' },
    ],
    week: ['认识 Python', '变量与类型', '条件判断', '循环练习', '小练习与复盘'],
    tasks: [
      { title: '了解 Python 能做什么', detail: '阅读入门介绍，记下一个想做的小工具', minutes: 10 },
      { title: '写下你的第一行 Python', detail: '运行程序，试着修改输出内容', minutes: 25 },
      { title: '用自己的话回顾今天的收获', detail: '记录遇到的问题，留给下一次学习', minutes: 10 },
    ],
  },
  {
    id: 'exam', label: '考试备考', title: '高等数学备考', icon: 'book', duration: '12 周', minutes: 60,
    basis: '有基础', mark: '∫', mapLabels: ['自测', '专题', '模拟'], adjustedMinutes: 30,
    adjustment: '先用 10 分钟整理范围，再用 20 分钟做一组基础题。其余自测题留到下一次。',
    goal: '我想用 12 周复习高等数学，已有基础，每天可以投入 1 小时。',
    outcome: '把备考范围，变成有节奏的复习',
    stages: [
      { weeks: '第 1—4 周', title: '梳理知识，找到薄弱环节', detail: '极限 · 导数 · 积分', status: '从这里开始' },
      { weeks: '第 5—9 周', title: '专题练习，连接解题方法', detail: '分类练习 · 错题整理 · 查漏补缺', status: '' },
      { weeks: '第 10—12 周', title: '模拟与复盘，稳定答题节奏', detail: '限时练习 · 错题回顾 · 考前整理', status: '' },
    ],
    week: ['基础自测', '极限的概念', '极限计算', '连续性练习', '整理本周错题'],
    tasks: [
      { title: '整理考试范围与复习资料', detail: '确认要复习的章节与可用时间', minutes: 15 },
      { title: '完成一次基础自测', detail: '记录解题过程，标记不熟悉的知识点', minutes: 35 },
      { title: '整理薄弱点与疑问', detail: '为接下来的复习找到重点', minutes: 10 },
    ],
  },
  {
    id: 'english', label: '语言学习', title: '日常英语表达', icon: 'language', duration: '6 周', minutes: 30,
    basis: '有基础', mark: 'Aa', mapLabels: ['跟读', '对话', '表达'], adjustedMinutes: 15,
    adjustment: '用 5 分钟听自我介绍，再用 10 分钟说一遍。回听录音安排到下一次。',
    goal: '我想用 6 周练习日常英语表达，有基础但不敢开口，每天可以练习 30 分钟。',
    outcome: '从熟悉的场景，开始自在地表达',
    stages: [
      { weeks: '第 1—2 周', title: '熟悉常用表达，开始开口', detail: '自我介绍 · 日常话题 · 跟读', status: '从这里开始' },
      { weeks: '第 3—4 周', title: '在具体场景里练习表达', detail: '情景对话 · 听说练习 · 表达积累', status: '' },
      { weeks: '第 5—6 周', title: '连接句子，完整表达自己的想法', detail: '话题练习 · 录音回顾 · 整理复盘', status: '' },
    ],
    week: ['自我介绍', '描述日常', '表达喜好', '情景对话', '录音与回顾'],
    tasks: [
      { title: '听一段简短的自我介绍', detail: '记录三个自己也能用到的表达', minutes: 10 },
      { title: '说一段自己的自我介绍', detail: '先写关键词，再尝试自然地说出来', minutes: 15 },
      { title: '回听录音，记录一个进步', detail: '找到明天可以继续练习的地方', minutes: 5 },
    ],
  },
] as const;
