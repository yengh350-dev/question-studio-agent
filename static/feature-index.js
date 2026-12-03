export const hint = "搜索教材、出题、组卷或改答案";
export const roots = ["home","bank","assessments"];
// [route, title, parent path, purpose, search terms]
export const features = [
  ["/static/pilot.html","试用验收","出题工作台","运行内置样例并登记现场判断","采购 评估 试点 试用 留档 验收记录"],
  ["home","出题工作台","","从学段学科命题，或从教材和章节生成草稿","首页 教研 教材出题 讲义"],
  ["bank","审校与题库","","检查草稿、审校后入库","近似 重复 审核 定稿 导出"],
  ["assessments","试卷与课堂","","从题库组卷，再组织课堂测验","蓝图 组卷 排卷 试卷 档案"],
  ["school","中小学分科命题","出题工作台","按学段、年级和学科生成练习或模拟卷","小学 初中 高中 语文 数学 英语 学科 模拟卷 练习卷 试卷打印"],
  ["materials","教材书架","出题工作台","导入教材，浏览已有资料","教材资料 书架 文档 上传 文件"],
  ["compose","按教材出题","出题工作台 › 所选教材","选择章节、题型和题量，生成草稿","出题工作台 命题 配额 四种题型"],
  ["evidence","教材证据台","出题工作台 › 所选教材","定位定义、条件和可推导的原文","来源 引用 边界 证据"],
  ["revisions","教材换版","出题工作台 › 所选教材","核对新旧教材及受影响的试题","修订 版本 影响 对照"],
  ["parallel","平行卷实验室","试卷与课堂","分配两张卷中的试题，控制重合","A/B AB 双卷 重题"],
  ["practice","作答与讲评","试卷与课堂","批阅答卷并讲评","评分 批改 学生练习 简答"],
  ["exams","考试场次","试卷与课堂","发放座位、控制开考和关场","名册 班级 限时 邀请"],
  ["diagnostics","测验质量诊断","试卷与课堂 › 考试场次","查看同场试题表现和选项分布","统计 给分率 题余相关 信度"],
  ["rescoring","答案键复核","试卷与课堂 › 考试场次 › 测验质量诊断","试算修订选项对成绩的影响","改答案 复议 改分 评分标准 选项纠错"],
];

export function destination(route, locationHash, parent) {
  const [view, query] = locationHash.slice(1).split("?");
  const current = new URLSearchParams(query);
  const selected = new URLSearchParams();
  function retain(...keys) {
    for (const key of keys) if (current.get(key)) selected.set(key,current.get(key));
  }
  if ((["material","chapter","compose","evidence","revisions"].includes(view) || (view === "bank" && current.has("items"))) &&
      ["compose","evidence","revisions"].includes(route)) {
    retain("materialId");
    if (route !== "revisions") retain("chapterId");
  }
  const examViews = ["exams","diagnostics","rescoring"];
  const classroomViews = ["assessments","practice",...examViews];
  if (classroomViews.includes(view) && ["exams","practice"].includes(route)) retain("id","version");
  if (examViews.includes(view) && examViews.includes(route)) {
    retain("id","version","examId");
    if (route !== "exams") retain("slot");
  }
  const subject = selected.has("materialId") ? "教材" : selected.has("examId") ? "场次" : "试卷";
  const shared = selected.size ? " · 沿用当前" + subject : "";
  return {hash:route + (selected.size ? "?" + selected : ""), path:parent + shared};
}
