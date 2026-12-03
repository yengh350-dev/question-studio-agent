"use strict";

async function showSchoolProofs(panel,paper,route,{request,safe,url,go,current}) {
  const endpoint="/api/school-papers/"+encodeURIComponent(paper.id)+"/proof";
  const base={...route,edition:"teacher",issue:"1",revise:null};
  const sourceLink=url({...base,proof:null,code:null});
  const load=async(message="",code=route.code)=>{
    const data=await request(endpoint+(code?"?code="+encodeURIComponent(code):""));
    if(!current()) return;
    const selected=data.classes.find(entry=>entry.receipt.code===data.selected);
    const status=entry=>entry.pending?"待核对 "+entry.count+" 题":entry.notices.length?
      (entry.notices[0].handed_at?"已登记转交":"待登记转交"):"无需勘误";
    const selectUrl=code=>url({...base,proof:"1",code});
    const amount=data.classes.filter(e=>e.pending).length;
    const waiting=data.classes.filter(e=>e.notices[0]&&!e.notices[0].handed_at).length;
    const ledger='<nav class="proof-register" aria-label="选择印发班级"><h2>印发班级</h2><p>'+amount+' 份印发卷待核对 · '+waiting+' 单待转交</p>'+
      '<label class="proof-picker">选择班级<select aria-label="选择班级">'+data.classes.map(e=>
        '<option value="'+safe(e.receipt.code)+'" '+(e===selected?'selected':'')+'>'+safe(e.receipt.class_label)+' · V'+safe(e.receipt.version)+' · '+safe(status(e))+'</option>').join("")+'</select></label>'+
      '<ul>'+data.classes.map(e=>'<li><a href="'+selectUrl(e.receipt.code)+'" '+(e===selected?'aria-current="page"':'')+'>'+
        '<strong>'+safe(e.receipt.class_label)+'</strong><span>原卷 V'+safe(e.receipt.version)+'</span><small>'+safe(status(e))+'</small></a></li>').join("")+'</ul></nav>';
    // Mark only the differing span; keep shared context readable for long Chinese stems.
    function pairText(before,after) {
      const a=Array.from(before), b=Array.from(after);
      let left=0,right=0;
      while(left<a.length && left<b.length && a[left]===b[left]) left++;
      while(right<a.length-left && right<b.length-left && a[a.length-1-right]===b[b.length-1-right]) right++;
      return [a,b].map(chars=>{
        const end=chars.length-right, changed=chars.slice(left,end).join("");
        return safe(chars.slice(0,left).join(""))+(changed?'<mark>'+safe(changed)+'</mark>':'')+safe(chars.slice(end).join(""));
      });
    }
    function fieldView(f) {
      const label=safe(f.label), [oldText,newText]=pairText(f.before,f.after);
      return '<div class="proof-field"><h4>'+label+' <small class="'+(f.public?'public-field':'private-field')+'">'+
        (f.public?'学生题面':'教师留存')+'</small>'+(f.restored?' <small>恢复原卷</small>':!f.new?' <small>沿用上单</small>':'')+'</h4>'+
        '<div class="proof-difference"><div><span>'+(f.restored?"上次勘误":"原印")+'</span><p>'+oldText+'</p></div><div><span>现用</span><p>'+newText+'</p></div></div></div>';
    }
    function notice(n,code,latest) {
      const ref="/api/school-papers/issued/"+encodeURIComponent(code)+"/notices/"+n.sequence+"/";
      return '<article class="proof-notice"><div><strong>第 '+n.sequence+' 单</strong><small>V'+n.version+' · '+(n.student?'含学生用单':'仅教师留存')+
        ' · '+(n.handed_at?'已登记转交':latest?'待转交':'历史记录')+'</small></div><div class="proof-files">'+
        (n.student?'<a download href="'+ref+'student">学生勘误 Word</a>':'')+'<a download href="'+ref+'teacher">教师留存 Word</a>'+
        (latest&&!n.handed_at?'<button type="button" data-hand="'+n.sequence+'">登记已转交</button>':'')+'</div></article>';
    }
    let sheet;
    if(selected) {
      const rec=selected.receipt, history=selected.notices;
      const details=data.changes.map((r,i)=>'<details class="proof-question" '+(i===0&&selected.pending?'open':'')+'><summary>'+
        '<strong>第 '+r.number+' 题</strong><span>'+r.fields.map(f=>safe(f.label)).join("、")+'</span></summary>'+
        r.fields.map(fieldView).join("")+'</details>').join("");
      sheet='<article class="proof-sheet"><header><div><p class="proof-code">'+safe(rec.code)+'</p><h2>'+safe(rec.class_label)+'</h2></div>'+
        '<div class="proof-editions"><span>原卷 <b>V'+rec.version+'</b></span><span aria-hidden="true">→</span><span>校订稿 <b>V'+data.target.version+'</b></span></div></header>'+
        (selected.pending?'<p class="proof-summary">本次需核对 '+selected.count+' 题。'+(selected.student?'本班需转交学生用勘误单，教师留存单可另行下载。':'仅教师依据有变化，本次生成教师留存单。')+'</p>':
        '<p class="proof-summary">'+(history.length?'本班已留存勘误单，可从下方记录取回。':'本班已印题目与当前校订稿一致。')+'</p>')+details+
        (selected.pending?'<button class="button primary proof-publish" type="button" data-publish>签发本班勘误单</button>':'')+
        '<p role="status" class="proof-status"></p>'+
        (history.length?'<section class="proof-log"><h3>签发与转交</h3>'+notice(history[0],rec.code,true)+
          (history.length>1?'<details><summary>查看 '+(history.length-1)+' 份历史勘误单</summary>'+history.slice(1).map(n=>notice(n,rec.code,false)).join("")+'</details>':'')+'</section>':'')+'</article>';
    } else {
      sheet='<section class="proof-sheet"><h2>尚无班级印发记录</h2><p>在卷面登记班级后，可在这里核对该班使用的版本。</p><a href="'+sourceLink+'">返回班级印发</a></section>';
    }
    panel.innerHTML='<section class="school-proof"><header class="proof-mast"><div><a href="'+sourceLink+'">返回班级印发</a>'+
      '<h1>印后勘误</h1><p>'+safe(data.target.title)+'</p></div></header><div class="proof-layout">'+(selected?ledger:'')+sheet+'</div></section>';
    panel.querySelector(".proof-picker select")?.addEventListener("change",event=>go({...base,proof:"1",code:event.target.value}));
    const output=panel.querySelector(".proof-status");
    if(!output) return;
    output.textContent=message;
    async function save(button,isPublish) {
      if(button.disabled) return;
      button.disabled=true;output.textContent=isPublish?"正在保存勘误单…":"正在登记…";
      try {
        const rec=selected.receipt;
        if(isPublish) await request(endpoint,{method:"POST",data:{code:rec.code,target:data.target.id}});
        else await request("/api/school-papers/issued/"+encodeURIComponent(rec.code)+"/notices/"+button.dataset.hand+"/handover",{method:"POST",data:{}});
        await load(isPublish?"已签发 "+rec.class_label+" 的勘误单。":"已登记本班勘误单的线下转交。",rec.code);
      } catch(error) {
        output.textContent=error.message;
        if(error.status===409) {
          const refresh=document.createElement("button");refresh.type="button";refresh.textContent="重新核对";
          refresh.onclick=()=>go({...base,proof:"1",code:selected.receipt.code});output.append(" ",refresh);
        } else button.disabled=false;
      }
    }
    const publish=panel.querySelector("[data-publish]"),hand=panel.querySelector("[data-hand]");
    if(publish) publish.onclick=()=>save(publish,true);
    if(hand) hand.onclick=()=>save(hand,false);
  };
  await load();
}
