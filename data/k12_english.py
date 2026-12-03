"""Original school English sources and tasks. The reading key is derived after option shuffling."""

# Short texts progress from locating an explicit detail to qualifying an evidence-based claim.
# Each row supplies a source, four possible responses (key first), and a constructed response.
TEXTS = {
  3: ("At my desk", "Mia: Is this your red bag, Ben?\nBen: My bag is blue. The red bag is Lily's.\nMia: Here you are, Lily!\nLily: Thank you!",
      "Whose bag is red?", ["Lily's.","Ben's.","Mia's.","We do not know."],
      "What colour is Ben's bag?", "It is blue.", "颜色对应 Ben 的书包；可用 Blue 或完整句作答。"),
  4: ("Picnic note", "Hi Sam,\nWe have apples and bread for our picnic. Can you bring water? Meet us at the school gate at ten. If it rains, we will eat in our classroom.\nJo",
      "What does Jo ask Sam to bring?", ["Water.","Apples.","Bread.","A school bag."],
      "It is raining. Where will the children eat?", "In their classroom.", "找出下雨时的安排；地点正确即可。"),
  5: ("Library helpers", "On Tuesday our class helps in the library. Maya puts the books on the shelves. Tom wants to make a poster, but the new students cannot find the reading room. He walks there with them first. After lunch he starts his poster.",
      "What does Tom do before lunch?", ["He shows new students the way.","He finishes the poster.","He puts books on the shelves.","He closes the library."],
      "Why does Tom change his plan?", "The new students need help finding the reading room.", "说出新生找不到阅览室，Tom 先带路；语义相当即可。"),
  6: ("Two ways home", "Lee usually takes Bus 6 home. On Friday he reads a notice: Bus 6 does not stop at Market Street this afternoon. He could walk to the next stop, but his little sister is tired. He asks their aunt to meet them at the library across the road.",
      "Why does Lee call his aunt?", ["The bus stop is closed and his sister is tired.","The library has closed early.","His sister wants to buy a ticket.","There are no buses all week."],
      "Write Lee's message to his aunt. Include a place and a reason.", "Can you meet us at the library? Bus 6 is not stopping here and my sister is tired.", "地点明确；原因与临时停站或妹妹疲惫相符。"),
  7: ("The empty shelf", "The class book swap opened on Monday. By lunch the shelf was empty. Our teacher thought nobody had brought a book, but the sign-in sheet told another story. Eight books had arrived before school and eight had already found new readers. On Tuesday we put a return box beside the shelf.",
      "What does the sign-in sheet show?", ["The books were taken by new readers.","No books arrived on Monday.","Eight books were returned at lunch.","The teacher closed the swap."],
      "Explain why an empty shelf could give the teacher a wrong idea.", "It shows what is there now, but not what arrived or was taken earlier.", "指出现场数量与先前借入借出之间的区别，并引用记录。"),
  8: ("A quieter bell", "During a school play, the loud bell interrupted the final scene. A student suggested turning the bell off for the whole day. The stage manager checked the timetable and offered another plan: move the next performance ten minutes later. The bell would still guide the other classes, and the audience could hear the ending.",
      "Which need does the manager's plan take into account?", ["Other classes still need the bell.","The play must be shorter.","The audience wants a louder bell.","The actors need a day off."],
      "Compare the two plans. What would change and what would stay the same under the manager's plan?",
      "The performance would start later, while the bell and other classes' timetable would stay the same.", "准确对比调整的对象；说明保留的安排。"),
  9: ("A report for the walking club", "After new signs were added, more walkers used the river path. A club member wrote, 'The signs brought everyone here.' The club secretary checked the dates. The new signs appeared on the same weekend that the hill path closed for repairs. She kept the headcounts but changed the title of the report.",
      "Which title best fits the evidence?", ["River path use rose during two local changes","New signs proved to be the only cause","Hill path repairs ended on the first day","Every walker preferred the river route"],
      "Give one reason for changing the title and suggest one more piece of evidence.",
      "The closure might also explain the rise. Counts after the hill path reopens, or interviews asking walkers why they switched, would help.", "提及同时发生的另一变化；提出与因果判断直接相关的补充证据。"),
  10: ("Museum label", "A museum received a kitchen scale with a note calling it 'the first scale used in the town market'. A dated photograph shows it there in 1934. An earlier shop catalogue lists a similar model but gives no buyer's name. The curator replaces 'the first' with 'documented in use by 1934'. A visitor complains that the new label sounds less exciting.",
      "Why does the curator change the label?", ["The photograph supports a date but not priority.","The photograph names the first buyer.","The catalogue proves the scale was never used.","Visitors do not want historical dates."],
      "Reply to the visitor in two sentences. Explain what can be said with confidence and what remains unresolved.",
      "The photograph places the scale in the market by 1934. Neither source shows that no earlier scale was used there.", "区分有据可证的时间与尚待证实的先后关系。"),
  11: ("Who answered?", "A council invited comments on a proposed late bus. The online form received 240 replies, most in favour. A planner noticed that the invitation had been sent mainly through a university mailing list. She kept the replies and set up short interviews at a hospital and a factory when the evening shifts ended. Her colleague asked why she did not simply throw out the first survey.",
      "Which statement best explains the planner's decision?", ["The replies describe one group; other groups still need a voice.","A bigger number always removes sampling bias.","Shift workers must oppose the service.","Interview answers are always more accurate."],
      "What can the first survey tell the council? Why do the interviews add value?",
      "It shows the views of respondents reached through the university list. Interviews can reach shift workers missed by that channel; neither source alone establishes the whole town's view.", "明确已有证据的适用人群；联系招募渠道说明增补访谈的价值与限度。"),
  12: ("A map with margins", "A flood map was published with a crisp blue boundary. Residents outside it assumed that their homes could never flood. The mapping team had actually marked the reach of one modelled event using a limited series of measurements. In the next edition, the team kept the boundary, added a shaded margin and printed the model assumptions alongside it. One editor argued that the extra information would weaken public trust. Another replied that trust in an unexplained line was already misplaced.",
      "What do the shaded margin and printed assumptions do together?", ["They make the conditions and uncertainty of the boundary visible.","They guarantee that all homes in the margin will flood.","They replace measurement with public opinion.","They withdraw the original model entirely."],
      "Evaluate the second editor's reply. Use one detail from the text and acknowledge a possible difficulty for readers.",
      "Readers had treated one modelled event as a guarantee, so revealing assumptions could support better judgement. But a shaded margin also needs a plain-language legend to avoid a second misunderstanding.", "用文本证据支持或质疑观点；解释公众理解上的困难；接受证据充分的其他论证。"),
}

EXTRA_TEXTS = {
  3: ("Lost and found","Amy: Is this your ruler?\nMax: No. My ruler is short.\nAmy: This ruler is long.\nIvy: It is mine. Thank you!",
      "Who has a short ruler?",["Max.","Ivy.","Amy.","Nobody."],"What is Ivy looking for?","Her long ruler.","说清物品，能说明长短更好。"),
  4: ("Art club","Please bring a pencil on Thursday. We have paper and paint in the art room. Our club starts after lunch. This week we are drawing the school garden.",
      "What must the children bring?",["A pencil.","Paint.","Paper.","Lunch for everyone."],"Where is the paint?","In the art room.","地点信息准确，接受简短回答。"),
  5: ("A different seat","When Cara joined the class, she sat near the door. The teacher moved a map from the back wall to the front. Now Cara can read the map from her seat. 'I like it here,' she says. Her seat has not moved at all.",
      "What has changed?",["The map is now at the front.","Cara has a new desk.","The door is at the back.","The classroom is smaller."],
      "Why is Cara happy although her seat is the same?","She can now see the map from her seat.","交代地图位置变化带来的实际好处。"),
  6: ("One more stop","Ravi and Lucy are going to the sports centre. The bus driver says the stop by the main door is closed. They get off one stop earlier. Lucy has a map and finds a short walk through the park. They reach the centre before their swimming lesson begins.",
      "Why do Ravi and Lucy get off early?",["Their usual stop is closed.","The swimming lesson is over.","They want to draw a map.","The driver has lost the way."],
      "Tell a friend which route to take today.","Get off one stop early and walk through the park.","说清提前下车和穿过公园两步。"),
  7: ("Not missing","The school team could not find its red shirts before a match. Leo looked at the list on the cupboard door. Next to 'shirts' someone had written 'washed, drying in Room 6'. The shirts were ready in ten minutes. Leo pinned a new note on the door before the team left.",
      "How did Leo find the shirts?",["He read the note about Room 6.","He asked the other team.","He washed them again.","He looked under the cupboard."],
      "Write a useful new note for the people who will look for the shirts next.","The team has taken the shirts to the match. We will return them afterwards.","说明目前去向并提供下一步信息。"),
  8: ("Keeping both names","The walking club voted for a name for a new route. 'River Walk' won, but older residents called the path 'Mill Lane'. The organiser put River Walk at the top of the sign and added Mill Lane below it. A visitor could follow the map, while local people could still give directions using the older name.",
      "Why does the sign include both names?",["To serve visitors and local residents.","Because nobody voted.","Because the river moved.","To name two different paths."],
      "How might a visitor benefit from knowing the older name?","The visitor could understand directions from people who still say Mill Lane.","从访客的实际处境说明两套名称的联系。"),
  9: ("The shorter queue","For a week, pupils timed the queue at the lunch counter. The average wait was shorter than the week before. A pupil credited a new menu board. The cook pointed out that an entire year group had been away on a trip for three days of the trial.",
      "What should the report take into account?",["Fewer pupils may have joined the queue.","No one could read the board.","Pupils had stopped eating lunch.","The trial lasted a month."],
      "Suggest a fairer comparison before giving all the credit to the board.","Compare waiting times with similar numbers of pupils present, or repeat the trial after the year group returns.","联系人数条件，给出可行的比较方法。"),
  10: ("The seed envelope","An envelope in the school garden is marked 'best beans'. A notebook says the seeds came from the tallest plant last summer. It also says that this plant grew beside the water tap. The garden club proposes planting the seeds beside several other varieties under similar conditions.",
      "What question is the new trial designed to answer?",["Whether the seeds still perform well under comparable conditions.","Whether the old plant grew near water.","Whether beans need labels.","Whether the tallest plant was measured at all."],
      "Explain why 'best' is too strong a claim on the present evidence.","One plant was tallest in a favourable position. That observation does not isolate variety or define all the traits that make beans valuable.","指出单株、位置或评价指标中的两个限制。"),
  11: ("Seats used twice","A theatre counted occupied seats at two short performances and added the figures. Its report announced that 300 different people had attended. A volunteer noticed a family who had stayed for both performances. She proposed reporting seat use and distinct visitors separately.",
      "Which problem does the volunteer identify?",["The same visitor may appear in both counts.","Some seats faced the wrong way.","Both performances were cancelled.","Every family stayed twice."],
      "Propose one method to estimate distinct visitors and explain one limitation.","Issue one anonymous card per visitor and count new cards. Visitors who lose a card or do not collect one could still bias the estimate.","给出可执行的方法，并说清至少一个失效条件。"),
  12: ("The archive of replies","Researchers studying a factory town found a box of letters from customers praising a small workshop. One member inferred that nearly all customers had been satisfied. An archivist noticed that the box was labelled 'letters for the display case'. No record listed the letters that had been discarded. The researchers kept the letters but rewrote their conclusion.",
      "Which conclusion is most defensible?",["Some customers expressed praise that the workshop chose to display.","Nearly every customer approved of the workshop.","Dissatisfied customers never wrote letters.","The archivist knows how many letters were discarded."],
      "Distinguish the value of the surviving letters from the limit created by the selection process.",
      "They reveal examples of praise and what the workshop wished to display. Selection for display and an unknown number of missing letters prevent a reliable estimate of overall satisfaction.","区分文本内容的证据价值和对总体进行推断时的取样偏差。"),
}


# A verbatim clue for each passage supports the evidence question in the teacher edition.
CLUES = {
    "At my desk": "The red bag is Lily's.", "Lost and found": "Max: No. My ruler is short.",
    "Picnic note": "Can you bring water?", "Art club": "Please bring a pencil on Thursday.",
    "Library helpers": "He walks there with them first.", "A different seat": "moved a map from the back wall to the front",
    "Two ways home": "Bus 6 does not stop at Market Street this afternoon. He could walk to the next stop, but his little sister is tired.",
    "One more stop": "the stop by the main door is closed",
    "The empty shelf": "eight had already found new readers", "Not missing": "washed, drying in Room 6",
    "A quieter bell": "The bell would still guide the other classes",
    "Keeping both names": "local people could still give directions using the older name",
    "A report for the walking club": "the same weekend that the hill path closed for repairs",
    "The shorter queue": "an entire year group had been away on a trip",
    "Museum label": "documented in use by 1934",
    "The seed envelope": "beside several other varieties under similar conditions",
    "Who answered?": "sent mainly through a university mailing list",
    "Seats used twice": "a family who had stayed for both performances",
    "A map with margins": "added a shaded margin and printed the model assumptions alongside it",
    "The archive of replies": "letters for the display case",
}

WRITING = {
  3: ("Show and tell","Introduce a school object. Say what it is and give its colour.","例如：This is my pencil. It is blue."),
  4: ("A class invitation","Invite a friend to a class picnic. Give the time, the place and one thing to bring.","例如：Come to our picnic at ten in the park. Please bring some water."),
  5: ("A new club member","Write a short welcome note for a new member. Explain one activity and how you can help.","欢迎语、具体活动和一项可执行的帮助均可识别。"),
  6: ("A change of plan","Write a message about a change to a class activity. Give the original plan, the new plan and one reason.","清楚交代原安排、新安排和变动原因。"),
  7: ("A useful sign","Write a sign for a class book swap and a short note explaining one rule.","告示交代如何参加，说明给出一条规则的理由。"),
  8: ("Different needs","Email a club leader to suggest a timetable change. Explain how it helps two groups.","礼貌提出具体更改，分述对两个群体的影响。"),
  9: ("A balanced report","Your school tested a new noticeboard. Write a short report that separates one observation, a possible cause and a next step.","区分观察与解释，提出可行的核查方法。"),
  10: ("A caption worth checking","Write to a student editor about an overconfident caption. Offer a more precise version and explain why it is better.","以清楚的例子限制过强断言，提出更准确的措辞。"),
  11: ("Letter to a committee","Propose a way to collect feedback on evening study hours. Discuss who might be missed and how your plan would reach them.","方案交代目标群体和两个以上渠道，并讨论可能遗漏的人及补救办法。"),
  12: ("Making uncertainty useful","Write an editorial for a school website. Argue how public information can be both clear and honest about uncertainty. Address an objection.","提出清晰立场，运用具体事例，并回应一种有力的反对意见。"),
}


def question(kind, stem, answer, rubric, points, lines, **extra):
    return dict(kind=kind,stem=stem,answer=answer,rubric=rubric,points=points,lines=lines,**extra)


def build(grade, rng, mode):
    if grade < 3:
        color = rng.choice(["blue","red","yellow"])
        noun = rng.choice(["pencil","book","bag"])
        stations = [dict(title="听一听，指一指",instruction="教师出示真实物品或颜色卡，口头发指令。",items=[
            question("oral",f"Listen and point: Find something {color}.",f"指认现场任意{color}颜色的物品。","观察能否听辨颜色，并说出或指出相符物品。",4,0)])]
        if grade == 1:
            prompt = f"Greet a friend and show your {noun}."
            model = f"Hello! This is my {noun}."
        else:
            prompt = f"Ask for a {noun}, then thank your partner."
            model = f"Can I have a {noun}, please? — Here you are. — Thank you!"
        stations.append(dict(title="与同伴对话",instruction="两人轮流说，可以配合手势。",items=[
            question("oral",prompt,model,"关注问候或请求是否得体、对方能否理解。",4,0)]))
        if mode=="mock":
            stations.append(dict(title="小小展示台",instruction="任选桌上一件物品，给同伴一个小提示。",items=[
                question("oral","Describe its colour. Let your partner guess the object.",
                         "例如 It is blue. — Is it your bag? 接受与实物相符的表达。",
                         "描述清楚，伙伴能找出对应物品，并能回应伙伴的猜测。",4,0)]))
        return stations
    title,source,stem,options,q2,a2,rubric=rng.choice((TEXTS[grade],EXTRA_TEXTS[grade]))
    shuffled=options.copy()
    rng.shuffle(shuffled)
    correct="ABCD"[shuffled.index(options[0])]
    reading = dict(title="阅读理解",instruction="Read the text and answer the questions.",
                   stimulus=dict(type="passage",title=title,text=source),
                   items=[question("choice",stem,correct,"核对所选项与文本证据是否一致。",6,1,options=shuffled),
                          question("short",q2,a2,rubric,14,3)])
    day1,day2 = rng.choice([("Monday","Wednesday"),("Tuesday","Thursday"),("Wednesday","Friday")])
    time = rng.choice(["3:30","3:40","4:00"])
    schedule=dict(type="table",title="After-school club",headers=["Day","Club","Room","Time"],
                  rows=[[day1,"Art","Room 2",time],[day2,"Music","Room 4","4:10"]])
    if grade < 7:
        task,expected = "Read the table. When and where is the art club?", f"It meets on {day1} at {time} in Room 2."
    else:
        task,expected = (f"A visitor is coming on {day2} to join Art in Room 4. Write a two-sentence correction.",
                         f"Music meets in Room 4 on {day2}. For Art, come to Room 2 on {day1} at {time}.")
    if grade >= 10:
        repeat = rng.choice([18,21,24])
        schedule = dict(type="table",title="Revision sessions: attendance log",
                        headers=["Day","Visits","Repeat visits"],
                        rows=[[day1,"40",str(repeat)],[day2,"32","6"]])
        task = f"An editor says more people tried a session for the first time on {day1}. Check the claim, citing both days. A repeat visit is any visit after the person's first."
        expected = f"First visits: {40-repeat} on {day1}, against 26 on {day2}. The editor's claim is unsupported despite the higher total on {day1}."
    schedule_group=dict(title="信息获取与交际",instruction="Check the figures in the attendance log." if grade>=10 else "Use the club schedule.",stimulus=schedule,
                        items=[question("short",task,expected,("两日首次参加人数各3分，与断言比较并准确解释4分。" if grade>=10 else "关键信息6分，表述清楚4分；可换用其他表达。"),10,2)])
    if mode=="practice":
        return [reading,schedule_group]
    heading,writing,example=WRITING[grade]
    genre = "oral" if grade==3 else "writing"
    expression=dict(title="口头表达" if genre=="oral" else "书面表达",instruction=heading,
                    items=[question(genre,writing,example,"任务信息10分，表达与组织10分，语言准确性10分。",30,0 if genre=="oral" else 10 if grade>=10 else 7)])
    # Editing and composition are assessed separately. Error correction changes by school band.
    if grade <= 6:
        line,polished,reason = "The music club meet in Room 4.","The music club meets in Room 4.","单数主语 the music club，动词用 meets。"
    elif grade <= 9:
        line,polished,reason = "If it will rain tomorrow, we will meet inside.","If it rains tomorrow, we will meet inside.","if 引导的真实条件从句用一般现在时。"
    else:
        line,polished,reason = ("Only after the meeting ended the students noticed the missing page.",
                                "Only after the meeting ended did the students notice the missing page.",
                                "Only 加状语置于句首引起主句部分倒装；用 did 后实义动词用原形。")
    repair=dict(title="语言运用",instruction="Keep the original meaning.",items=[
        question("short","Correct the sentence: "+line,polished,reason+" 改正错误6分，意思完整4分。",10,2)])
    reading["items"].append(question("short","Copy a few words from the text that helped you choose the correct option. Explain the connection in English or Chinese.",
        f"可引用 “{CLUES[title]}”。结合上下文说明：{options[0]}",
        "找到对应词句5分，解释这些词句为何支持判断5分。接受其他有效证据。",10,2))
    if grade < 7:
        script=f"Hi, this is Anna. Please bring a pencil on {day1}. We will draw in the garden. Meet me at the big tree."
        prompts=[("What should you bring?","A pencil."),("Where will you meet Anna?","At the big tree.")]
    elif grade < 10:
        script=f"We planned to record our song on {day1}. The music room will be in use, so we will record on {day2} instead. Bring your own words. I already have the music."
        prompts=[("On which day will the recording take place?",day2),
                 ("What must you bring, and what does the speaker already have?","Bring your own words. The speaker already has the music.")]
    else:
        script=f"Here is an update on our survey. On {day1} we counted only people entering through the front gate. On {day2} a volunteer covered the side entrance as well. Before we announce a rise in visitors, please compare the front-gate counts separately."
        prompts=[("How did the method change between the two days?","The second count included the side entrance as well as the front gate."),
                 ("What comparison does the speaker request, and why?","Compare front-gate counts separately so the change in coverage is not mistaken for a change in visitor numbers.")]
    hearing = dict(title="听力理解",instruction="先看题，由教师朗读两遍，再回答。",teacher_script=script,items=[
        question("short",prompt,answer,"信息准确8分，表达清楚2分。",10,2)
        for prompt,answer in prompts])
    return [hearing,schedule_group,reading,repair,expression]
