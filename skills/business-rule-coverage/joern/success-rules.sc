// Finds success rules in a Joern code property graph and writes them as candidates for rule-coverage --success-from.
// Joern supplies the control dependence (what runs because of a condition) and the data flow (where a value goes).
// What counts as a rule is decided here, the same way for every run; the verdict against the tests is not made here.
// Run by scripts/success-rules-joern.sh. Parameters: cpgFile, out.
import io.shiftleft.semanticcpg.language.*
import io.shiftleft.codepropertygraph.generated.nodes.*
import io.joern.dataflowengineoss.language.*
import scala.collection.mutable
import scala.util.Try

case class Rule(kind: String, group: String, file: String, method: String, lines: Seq[Int], deciding: Int, taken: Seq[Int],
                cond: String, effects: Seq[String], literals: Seq[String], handlers: Seq[String])
case class Skipped(file: String, method: String, reason: String)

@main def main(cpgFile: String, out: String) = {
  importCpg(cpgFile)
  val http = Set("GetMapping", "PostMapping", "PutMapping", "DeleteMapping", "PatchMapping", "RequestMapping")
  val errorBuilders = Set("badRequest", "notFound", "unprocessableEntity", "unprocessableContent", "internalServerError")
  val entities = cpg.typeDecl.where(_.annotation.name("Entity", "Document", "Table")).l
  val entityNames = entities.map(_.name).toSet
  val repos = cpg.typeDecl.filter(_.inheritsFromTypeFullName.exists(_.endsWith("Repository"))).fullName.toSet
  val skipped = mutable.ListBuffer[Skipped]()

  // ---- endpoints and the methods each one reaches (calls, lambdas, method references)
  val handlers = cpg.method.filter(_.annotation.name.exists(http.contains)).l
  val handlerIds = handlers.map(_.id).toSet
  def rest(m: Method) = m.typeDecl.exists(_.annotation.name.exists(_ == "RestController")) || m.annotation.name.exists(_ == "ResponseBody") ||
    m.methodReturn.typeFullName.contains("ResponseEntity")
  def referenced(n: AstNode): List[Method] = n.ast.collectAll[MethodRef].flatMap(r => Try(r.referencedMethod).toOption).l
  val calls = mutable.Map[Long, List[Method]]()
  def callees(m: Method) = calls.getOrElseUpdate(m.id, m.call.flatMap(_.callee(using NoResolve)).filterNot(_.isExternal).l ++ referenced(m))
  val reachedFrom = mutable.LinkedHashMap[Long, (Method, mutable.LinkedHashSet[String])]()
  for (h <- handlers) {
    val name = h.filename + ":" + h.lineNumber.getOrElse(0)
    val seen = mutable.Set[Long]()
    var todo: List[Method] = h :: h.typeDecl.method.filter(_.annotation.name.exists(Set("ModelAttribute", "InitBinder").contains)).l
    while (todo.nonEmpty) {
      val m = todo.head; todo = todo.tail
      if (seen.add(m.id)) {
        reachedFrom.getOrElseUpdate(m.id, (m, mutable.LinkedHashSet[String]()))._2 += name
        todo = callees(m) ++ todo
      }
    }
  }
  val reached = reachedFrom.values.map(_._1).toList
  val methods = reached.filterNot(m => Set("toString", "hashCode", "equals").contains(m.name))

  // ---- places Joern gave up on without failing
  val root = java.nio.file.Path.of(cpg.metaData.root.head)
  val inGraph = cpg.file.name.toSet
  val walk = java.nio.file.Files.walk(root)
  try walk.filter(_.toString.endsWith(".java")).map(root.relativize(_).toString.replace('\\', '/')).sorted.forEach { f =>
    if (!inGraph(f) && !f.endsWith("package-info.java") && !f.endsWith("module-info.java")) skipped += Skipped(f, null, "file missing from the graph: Joern could not parse it")
  } finally walk.close()
  // The data-flow pass skips a method with more than 4000 definitions and at most logs that: no edge is left inside it.
  for (m <- reached if m.ast.isIdentifier.nonEmpty && !m.ast.collectAll[CfgNode].exists(_._reachingDefOut.nonEmpty))
    skipped += Skipped(m.filename, nameOf(m), "Joern computed no data flow here (it gives up on very large methods, above 4000 definitions)")

  def nameOf(m: Method): String = m.fullName.takeWhile(_ != ':').replaceAll("\\.([^.]+)$", "#$1")
  def isRepoCall(c: Call) = repos.exists(r => c.methodFullName.startsWith(r + "."))
  def repoName(c: Call) = c.methodFullName.takeWhile(_ != ':').split('.').dropRight(1).last.stripSuffix("Repository")
  def isError(n: AstNode): Boolean = n.ast.isCall.exists(c => errorBuilders(c.name) || c.name == "status" && c.argument.code.exists(_.matches(".*(BAD_|NOT_FOUND|CONFLICT|UNPROCESS|UNAUTH|FORBID|[45]\\d\\d).*")))

  // ---- where a value matters
  val restReturns = handlers.filter(rest).flatMap(_.ast.isReturn).filterNot(isError).flatMap(_.astChildren.collectAll[Expression]).l
  def ownWrites(m: Method) = m.assignment.filter(_.argument(1).code.startsWith("this.")).map(a => (a.argument(1).code.stripPrefix("this."), a.argument(2))).l
  val fieldWrites = entities.flatMap(e => e.method.l.flatMap(ownWrites).map((f, v) => (s"db:${e.name}.$f", v)))
  val saves = cpg.call.name("save", "saveAll", "saveAndFlush").filter(isRepoCall).l
  val views = cpg.call.name("addAttribute").filter(_.argument.size >= 2).map(c => ("view:" + c.argument(1).code.replace("\"", ""), c.argument.maxBy(_.argumentIndex))).l
  def typeOf(c: Call) = c.methodFullName.split("\\.<init>").head
  def constructorArguments(c: Call) = c.argument.filter(_.argumentIndex >= 1).filterNot(_.code == "this").l.sortBy(_.argumentIndex)
  // a record built in a return: its arguments are the response fields, named by the accessors in declaration order
  val records = (if (handlers.exists(rest)) reached else Nil).flatMap(m => m.ast.isReturn.ast.isCall.name("<init>").flatMap { c =>
    val fields = cpg.typeDecl.fullNameExact(typeOf(c)).filter(_.annotation.isEmpty).method.filter(x => !x.name.startsWith("<") && x.parameter.index.l == List(0)).name.l
    val args = constructorArguments(c)
    if (fields.nonEmpty && fields.size == args.size) args.zip(fields).map((a, f) => (s"response:$f", a)) else Nil
  }).distinct
  // map.put("field", value) in a handler that answers with the map
  def putKey(c: Call) = c.argument.filter(_.argumentIndex == 1).collectAll[Literal].code.headOption.map(_.replace("\"", ""))
  val puts = handlers.filter(rest).flatMap(_.ast.isCall.name("put")).flatMap(c => putKey(c).map(k => (s"response:$k", c.argument.maxBy(_.argumentIndex))))
  val sinks: List[(String, Expression)] = restReturns.map(("response:", _)) ++ records ++ puts ++ fieldWrites ++
    saves.flatMap(c => c.argument.filter(_.argumentIndex >= 1).map(a => ("db:" + repoName(c), a))) ++ views

  // Joern follows an object as a whole. A value given to a constructor is only in the fields the constructor puts it in,
  // so a getter of another field of that class does not carry it.
  val stored: List[(Expression, String, Set[String])] = reached.flatMap(_.ast.isCall.name("<init>")).distinct.flatMap { c =>
    val body = cpg.method.fullNameExact(c.methodFullName).l
    val args = constructorArguments(c)
    val parameters = body.flatMap(_.parameter.filter(_.index >= 1)).sortBy(_.index)
    if (parameters.size != args.size) Nil else args.zip(parameters).flatMap { (a, p) =>
      val fields = body.flatMap(ownWrites).filter((_, v) => v.ast.isIdentifier.name.exists(_ == p.name)).map(_._1).toSet
      Option.when(fields.nonEmpty)((a, typeOf(c), fields))
    }
  }
  def gettersOf(e: Expression, t: String) = e.ast.isCall.filter(c => c.methodFullName.startsWith(t + ".") && c.name != "<init>" && c.argument.forall(_.argumentIndex == 0)).name.l
  def reads(getter: String, field: String) = Set(field, "get" + field, "is" + field).exists(_.equalsIgnoreCase(getter))
  def flows(src: List[CfgNode]): Set[String] = if (src.isEmpty) Set() else {
    val ids = src.map(_.id).toSet
    val fields = stored.filter((a, _, _) => a.ast.id.exists(ids) || Iterator(a).reachableBy(src.iterator).nonEmpty)
      .groupMapReduce(_._2)(_._3)(_ ++ _)
    def otherField(e: Expression) = fields.exists((t, f) => gettersOf(e, t).nonEmpty && !gettersOf(e, t).exists(g => f.exists(reads(g, _))))
    sinks.filterNot((_, s) => otherField(s)).filter((_, s) => Iterator(s).reachableBy(src.iterator).nonEmpty).map(_._1).toSet
  }
  /** "db:Booking.points" says more than "db:Booking", "response:points" more than "response:". */
  def precise(all: Set[String]) = all.filterNot(e => all.exists(x => x != e && x.startsWith(if (e.endsWith(":")) e else e + ".")))

  // ---- what a branch does
  def last(n: AstNode): AstNode = n match { case b: Block if b.astChildren.nonEmpty => last(b.astChildren.l.last); case x => x }
  def loopJump(n: AstNode) = last(n) match { case c: ControlStructure => Set("CONTINUE", "BREAK").contains(c.controlStructureType); case _ => false }
  def emptyReturn(n: AstNode) = last(n) match { case r: Return => r.astChildren.isEmpty; case _ => false }
  def rejects(n: AstNode): Boolean = (last(n) match {
    case c: ControlStructure if c.controlStructureType == "THROW" => true
    case c: ControlStructure if c.controlStructureType == "IF" && c.whenFalse.nonEmpty => c.whenTrue.forall(rejects) && c.whenFalse.forall(rejects)
    case r: Return => isError(r)
    case c: Call if c.name == "<operator>.throw" => true
    case _ => false
  }) || n.ast.isCall.name.exists(Set("rejectValue", "reject", "sendError").contains)
  def presence(e: Expression): Boolean = e match {
    case c: Call if Set("<operator>.logicalAnd", "<operator>.logicalOr", "<operator>.logicalNot").contains(c.name) => c.argument.forall(presence)
    case c: Call if Set("<operator>.equals", "<operator>.notEquals").contains(c.name) => c.argument.code.exists(_ == "null")
    case c: Call => Set("isEmpty", "isBlank", "hasText", "hasLength", "isPresent").contains(c.name)
    case _ => false
  }
  def loopReturn(r: Return): Boolean = r.inAst.isControlStructure.filter(c => Set("WHILE", "FOR").contains(c.controlStructureType))
    .exists(w => w.ast.isLocal.name.exists(n => r.code.stripPrefix("return ").stripSuffix(";") == n))
  /** Everything that runs or not because of this condition, outside the if itself. */
  def dependent(cond: CfgNode, inside: Set[Long]): List[CfgNode] = {
    val seen = mutable.LinkedHashMap[Long, CfgNode]()
    var todo = cond.controls.filterNot(n => inside(n.id)).l
    while (todo.nonEmpty) {
      val n = todo.head; todo = todo.tail
      if (!seen.contains(n.id)) { seen(n.id) = n; todo = n.controls.filterNot(x => inside(x.id)).l ++ todo }
    }
    seen.values.toList
  }
  def listOf(c: Call) = c.argument(0).code.replaceAll(".*get(\\w+)\\(\\).*", "$1").stripPrefix("this.").toLowerCase
  def entityEffects(x: Method): List[String] = x.typeDecl.name.headOption.toList.flatMap(t => ownWrites(x).map((f, _) => s"db:$t.$f") ++ x.call.name("add").l.take(1).map(c => s"db:$t.${listOf(c)}"))
  /** object.setX(..): the answer changes where the object itself, or what its getter for x returns, is answered. */
  def setterEffects(c: Call): Set[String] = c.argument.filter(_.argumentIndex == 0).l match {
    case List(target: CfgNode) if c.argument.exists(_.argumentIndex == 1) =>
      val field = c.name.charAt(3).toLower.toString + c.name.drop(4)
      val t = c.methodFullName.takeWhile(_ != ':').split('.').dropRight(1).mkString(".")
      def comes(s: Expression) = Iterator(s).reachableBy(Iterator(target)).nonEmpty
      records.filter((_, e) => gettersOf(e, t).exists(reads(_, field)) && comes(e)).map(_._1).toSet ++
        Option.when(restReturns.exists(e => e.isIdentifier && e.propertiesMap.getOrDefault("TYPE_FULL_NAME", "") == t && comes(e)))(s"response:$field")
    case _ => Set()
  }
  def effects(side: List[AstNode], m: Method): Set[String] = {
    val all = side.flatMap(_.ast.l).distinct
    val inSide = all.collect { case c: Call => c }
    val declared = side.flatMap(_.ast.isLocal.name.l).toSet
    val assigned = inSide.filter(c => c.name.startsWith("<operator>.assignment") || c.name.matches("<operator>\\.(pre|post)(In|De)crement"))
      .filterNot(c => declared(c.argument(1).code)).map(_.argument(1)).collect { case e: CfgNode => e }
    val returned = all.collect { case r: Return if r.astChildren.nonEmpty && !isError(r) && !loopReturn(r) => r }
    val direct = inSide.flatMap { c =>
      if (isRepoCall(c) && c.name.matches("save.*|delete.*")) Set("db:" + repoName(c))
      else if (Set("add", "addAll", "remove", "clear").contains(c.name) && m.typeDecl.name.exists(entityNames)) Set(s"db:${m.typeDecl.name.head}.${listOf(c)}")
      else if (c.name == "<init>" && c.argument.size <= 1) Set()
      else c.callee(using NoResolve).filter(_.typeDecl.name.exists(entityNames)).flatMap(entityEffects).toSet
    }.toSet
    val handler = handlerIds(m.id)
    val put = if (handler && rest(m)) inSide.filter(_.name == "put").flatMap(putKey).map("response:" + _) else Nil
    val answer = if (handler && rest(m) && returned.nonEmpty) Set("response:") else Set()
    direct ++ put ++ inSide.filter(_.name.matches("set[A-Z].*")).flatMap(setterEffects) ++ answer ++ flows(assigned ++ (if (handler) Nil else returned.flatMap(_.astChildren.collectAll[Expression])))
  }

  // ---- text of a condition. Joern writes "A".equals(b) as this.equals(b); the literal is argument 0.
  def text(n: AstNode): String = {
    var s = n.code
    for (c <- n.ast.isCall.filter(_.code.startsWith("this.")).l; l <- c.argument.filter(_.argumentIndex == 0).collectAll[Literal]) {
      val at = s.indexOf(c.code)
      if (at >= 0) s = s.substring(0, at) + l.code + c.code.stripPrefix("this") + s.substring(at + c.code.length)
    }
    for (l <- referenced(n); b <- l.ast.isReturn.l.take(1); e <- b.astChildren.collectAll[Expression]) { // a lambda is a method of its own: put its text back
      s = s.replaceFirst("<lambda>", java.util.regex.Matcher.quoteReplacement(l.parameter.filter(_.index >= 1).name.l.lastOption.getOrElse("x") + " -> " + text(e)))
    }
    s.replaceAll("\\s+", " ")
  }

  // ---- the rules
  val rules = mutable.ListBuffer[Rule]()
  def linesOf(n: Iterable[AstNode]) = n.flatMap(_.ast.filterNot(_.isInstanceOf[Block]).lineNumber.l).toList.distinct.sorted.map(_.toInt)
  def strings(n: Iterable[AstNode]) = n.flatMap(_.ast.isLiteral.code.l).filter(_.startsWith("\"")).map(_.replace("\"", "")).toList.distinct.sorted
  def add(kind: String, group: String, m: Method, cond: AstNode, found: Set[String], taken: Seq[Int] = Nil, literals: Seq[String] = Nil) = {
    val lines = linesOf(cond :: referenced(cond).flatMap(_.ast.isReturn.l))
    if (found.nonEmpty && lines.nonEmpty) rules += Rule(kind, group, m.filename, nameOf(m), lines, lines.head, taken, text(cond), precise(found).toSeq.sorted, literals, reachedFrom(m.id)._2.toSeq)
  }
  val boolOps = Set("<operator>.logicalAnd", "<operator>.logicalOr", "<operator>.logicalNot", "<operator>.equals", "<operator>.notEquals", "<operator>.lessThan", "<operator>.greaterThan",
    "<operator>.lessEqualsThan", "<operator>.greaterEqualsThan", "equals", "equalsIgnoreCase", "contains", "startsWith", "endsWith", "isBefore", "isAfter", "isEmpty", "isBlank", "anyMatch")

  def read(m: Method): Unit = {
    for (is <- m.controlStructure.isIf; cond <- is.condition) {
      val thenS = is.whenTrue.l; val elseS = is.whenFalse.l
      val inside = is.ast.id.toSet
      val thenAssigned = thenS.ast.isCall.name("<operator>.assignment.*").l
      val after = dependent(cond, inside) // what runs only because the branch did not leave
      val exits = after.collect { case r: Return => r } ++ m.controlStructure.controlStructureType("THROW").filter(t => !inside(t.id) && t.lineNumber.exists(_ > is.lineNumber.getOrElse(0)))
      val lazyInit = presence(cond) && elseS.isEmpty && thenAssigned.size == 1 && thenS.ast.isCall.name.exists(_ == "<operator>.alloc") &&
        cond.code.stripPrefix("this.").startsWith(thenAssigned.map(_.argument(1).code.stripPrefix("this.")).headOption.getOrElse("?"))
      val returns = thenS.exists(t => last(t).isInstanceOf[Return])
      val onlyRejectsAfter = elseS.isEmpty && returns && exits.nonEmpty && exits.forall { case r: Return => isError(r); case _ => true }
      if (!thenS.exists(rejects) && !elseS.exists(rejects) && !lazyInit && !onlyRejectsAfter) {
        val leaves = elseS.isEmpty && thenS.exists(t => loopJump(t) || emptyReturn(t))
        val here = effects(thenS, m)
        val found = here ++ effects(if (leaves) after else elseS, m)
        val taken = if (leaves) thenS.flatMap(t => last(t).lineNumber).map(_.toInt) else linesOf(if (here.isEmpty) elseS else thenS)
        add("if", if (presence(cond) && !leaves) "presence" else "rule", m, cond, found, taken, strings(thenS))
      }
    }
    for (c <- m.call.name("<operator>.conditional") if !isError(c)) add("ternary", "rule", m, c.argument(1), flows(List(c)), Nil, strings(List(c.argument(2), c.argument(3))))
    for (c <- m.call.name("filter", "takeWhile", "dropWhile") if c.argument.exists(_.isInstanceOf[MethodRef])) {
      val chain = c.inAst.isCall.name.toSet
      if (!chain("findFirst") && !chain("findAny")) {
        val result = c.argument.collectAll[MethodRef].flatMap(r => Try(r.referencedMethod).toOption).flatMap(_.ast.isReturn).l
        result.headOption.foreach(b => add("filter", "rule", m, b.astChildren.collectAll[Expression].headOption.getOrElse(b), flows(List(c)).map(_ + "[]")))
      }
    }
    if (!m.name.contains("lambda")) for (c <- m.call.filter(x => boolOps(x.name))) c.astParent match {
      case p: Call if p.name == "<operator>.assignment" || p.name.startsWith("set") || p.name == "<init>" => add("expression", "rule", m, c, flows(List(c)))
      case _: Return if !handlerIds(m.id) => add("expression", "rule", m, c, flows(List(c)))
      case _: Return if rest(m) => add("expression", "rule", m, c, Set("response:"))
      case _ =>
    }
  }
  for (m <- methods) try read(m) catch { case _: StackOverflowError => skipped += Skipped(m.filename, nameOf(m), "too deeply nested for the query") }

  // if (x != null) return xs.filter(.. x ..) is one rule
  for (o <- rules.filter(r => r.kind == "if" && r.group == "presence").toList) {
    val names = "[a-zA-Z_]\\w*".r.findAllIn(o.cond).toSet -- Set("null", "isEmpty", "isBlank")
    rules.filter(r => r.kind == "filter" && r.file == o.file && r.lines.min >= o.lines.min && r.lines.min <= o.lines.max + 4 && names.exists(n => r.cond.matches(s".*\\b$n\\b.*"))).toList match {
      case List(in) => rules -= o; rules -= in; rules += in.copy(lines = (o.lines ++ in.lines).distinct.sorted, cond = o.cond + " -> " + in.cond)
      case _ =>
    }
  }

  // ---- output
  def q(s: String) = if (s == null) "null" else "\"" + s.flatMap { case '\\' => "\\\\"; case '"' => "\\\""; case c if c < ' ' => f"\\u${c.toInt}%04x"; case c => c.toString } + "\""
  def qs(l: Seq[String]) = l.map(q).mkString("[", ",", "]")
  val list = rules.toList.distinct.sortBy(r => (r.file, r.lines.min, r.kind, r.cond)).map(r =>
    s"""{"kind":${q(r.kind)},"group":${q(r.group)},"file":${q(r.file)},"method":${q(r.method)},"lines":[${r.lines.mkString(",")}],"deciding_line":${r.deciding},"taken_lines":[${r.taken.mkString(",")}],"condition":${q(r.cond)},"effects":${qs(r.effects)},"literals":${qs(r.literals)},"handlers":${qs(r.handlers)}}""")
  val gaps = skipped.toList.distinct.sortBy(s => (s.file, s.method)).map(s => s"""{"file":${q(s.file)},"method":${q(s.method)},"reason":${q(s.reason)}}""")
  java.nio.file.Files.writeString(java.nio.file.Path.of(out), s"""{"skipped":[${gaps.mkString(",\n")}],\n"rules":[\n${list.mkString(",\n")}\n]}\n""")
}
