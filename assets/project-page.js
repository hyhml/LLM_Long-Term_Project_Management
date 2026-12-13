'use strict';
const data = JSON.parse(document.getElementById('project-data').textContent);
const $ = id => document.getElementById(id);
const normal = text => text.normalize('NFC').toLowerCase();
function el(tag, text, cls) { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (cls) node.className = cls; return node; }
function fileLink(path, label) {
  const link = el('a', label || path);
  if (typeof path !== 'string') return link;
  if (/^https?:\/\//i.test(path)) link.href = path;
  else if (!/^[a-z][a-z0-9+.-]*:/i.test(path) && !path.startsWith('//')) link.href = '../' + path.split('/').map(encodeURIComponent).join('/');
  return link;
}
const nodes = data.tree?.content.nodes || [], byId = new Map(nodes.map(node => [node.node_id, node]));
const children = new Map(nodes.map(node => [node.node_id, []]));
for (const node of nodes) if (children.has(node.parent_id)) children.get(node.parent_id).push(node.node_id);
const collapsed = new Set(), positions = new Map();
let selected = null, scale = 1, graphLayout = null, treeMatches = new Set();
const statusLabels = {pending:'待【集中整理】', reviewed:'本版本已整理', 'changed-after-review':'整理后有新内容'};
const ideaLabels = {idea:'用户想法', current:'当前判断', superseded:'此前想法'};
const taskLabels = {pending:'待执行', active:'执行中', done:'已完成', blocked:'受阻'};
const nodeTasks = id => data.task_records.filter(task => (task.content.research_tree_refs || []).some(ref => ref.node_id === id));
const nodeReports = id => data.reports.filter(report => report.nodes.includes(id));
const nodeSources = id => data.sources.filter(source => source.nodes.includes(id));
const nodeNotes = id => data.discussions.filter(note => note.nodes.includes(id));
$('name').textContent = data.project_name;
$('objective').textContent = data.objective.objective;
$('revision').textContent = `项目版本 ${data.revision} · 框架 ${data.framework_version} · ${data.project_id}`;
document.title = data.project_name + ' · 【研究树】';
for (const text of [`${nodes.length} 个【研究节点】`, `${data.reports.length} 份已【归档】的【研究报告】`, `${data.discussions.filter(note => note.status !== 'reviewed').length} 条待整理的【研究思路记录】`]) $('counts').append(el('span', text));
$('tree-caption').textContent = data.tree?.title || '和用户讨论研究对象、关系与问题，确认后建立【研究树】。';
function ancestors(id) { const chain = []; const seen = new Set(); while (id && byId.has(id) && !seen.has(id)) { seen.add(id); chain.unshift(id); id = byId.get(id).parent_id; } return chain; }
function reveal(id) { for (const ancestor of ancestors(id).slice(0, -1)) collapsed.delete(ancestor); }
function focusNode(id, center = true) {
  if (!byId.has(id)) return;
  selected = id; reveal(id); renderTree(); showNode(id);
  if (center) centerNode(id);
}
function centerNode(id) {
  const position = positions.get(id); if (!position) return;
  $('viewport').scrollLeft = Math.max(0, (position.x + position.width / 2) * scale + parseFloat($('graph').style.left || '0') - $('viewport').clientWidth / 2);
  $('viewport').scrollTop = Math.max(0, (position.y + position.height / 2) * scale - $('viewport').clientHeight / 2);
}
function setScale(value, fit = false) {
  const viewport = $('viewport'), oldScale = scale;
  const cx = (viewport.scrollLeft + viewport.clientWidth / 2) / oldScale;
  const cy = (viewport.scrollTop + viewport.clientHeight / 2) / oldScale;
  scale = Math.max(0.03, Math.min(2, value));
  $('graph').style.transform = `scale(${scale})`;
  $('graph').style.left = Math.max(0, (viewport.clientWidth - (graphLayout?.width || 360) * scale) / 2) + 'px';
  $('space').style.width = (graphLayout?.width || 360) * scale + 'px';
  $('space').style.height = (graphLayout?.height || 210) * scale + 'px';
  $('zoom-level').textContent = Math.round(scale * 100) + '%';
  viewport.scrollLeft = fit ? 0 : Math.max(0, cx * scale - viewport.clientWidth / 2);
  viewport.scrollTop = fit ? 0 : Math.max(0, cy * scale - viewport.clientHeight / 2);
}
function fitTree() { if (graphLayout) setScale(Math.min(1, ($('viewport').clientWidth - 18) / graphLayout.width, ($('viewport').clientHeight - 18) / graphLayout.height), true); }
function svgElement(tag, attrs) { const node = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const [key,value] of Object.entries(attrs)) node.setAttribute(key,value); return node; }
function renderEdges() {
  const svg = $('tree-edges'); svg.replaceChildren(); if (!graphLayout) return;
  svg.setAttribute('viewBox', `0 0 ${graphLayout.width} ${graphLayout.height}`);
  const defs = svgElement('defs', {});
  for (const [id, color] of [['parent-arrow','#7793bc'],['dependency-arrow','#b97b2d']]) {
    const marker = svgElement('marker',{id,viewBox:'0 0 10 10',refX:'9',refY:'5',markerWidth:'6',markerHeight:'6',orient:'auto-start-reverse'});
    marker.append(svgElement('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:color}));defs.append(marker);
  }
  svg.append(defs);
  function draw(edge, dependency) {
    const from = positions.get(edge.from), to = positions.get(edge.to); if (!from || !to) return;
    let x1 = from.x + from.width/2, y1 = from.y + from.height, x2 = to.x + to.width/2, y2 = to.y;
    let d;
    if (dependency && from.depth === to.depth) {
      x1 = from.x + from.width/2; y1 = from.y; x2 = to.x + to.width/2; y2 = to.y;
      const lift = Math.min(y1,y2) - 30;
      d = `M ${x1} ${y1} C ${x1} ${lift} ${x2} ${lift} ${x2} ${y2}`;
    } else { const mid = (y1+y2)/2; d = `M ${x1} ${y1} C ${x1} ${mid} ${x2} ${mid} ${x2} ${y2}`; }
    const path = svgElement('path',{d, class:dependency?'dependency-edge':'tree-edge', 'marker-end':dependency?'url(#dependency-arrow)':'url(#parent-arrow)'});
    path.dataset.from=edge.from; path.dataset.to=edge.to;
    path.append(svgElement('title',{})); path.lastChild.textContent=`${byId.get(edge.from).title} → ${byId.get(edge.to).title}`;
    svg.append(path);
  }
  graphLayout.parentEdges.forEach(edge=>draw(edge,false));
  for(const edge of graphLayout.dependencyEdges) if($('dependencies').checked || edge.from===selected || edge.to===selected) draw(edge,true);
}
function renderTree() {
  const focusedNode = document.activeElement?.closest('.tree-node')?.dataset.nodeId;
  try { graphLayout = LTPMResearchLayout.layout(nodes,collapsed); }
  catch(error) { $('empty-tree').hidden=false; $('empty-tree').textContent='【研究树】暂时无法显示，请核对【正式记录】：'+error.message; $('graph').hidden=true; return; }
  $('tree-nodes').replaceChildren();positions.clear();
  for(const position of graphLayout.nodes) {
    const node=byId.get(position.id), box=el('article',undefined,'tree-node');positions.set(position.id,position);
    box.dataset.nodeId=position.id;
    Object.assign(box.style,{left:position.x+'px',top:position.y+'px',width:position.width+'px',height:position.height+'px'});
    box.classList.toggle('selected',position.id===selected);box.classList.toggle('match',treeMatches.has(position.id));
    const button=el('button',undefined,'node-main');button.type='button';button.dataset.nodeId=position.id;
    button.title=node.title+'\n'+node.question;button.setAttribute('aria-label',node.title+'：'+node.question);
    button.setAttribute('aria-pressed',String(position.id===selected));
    button.append(el('strong',node.title),el('span',node.question,'question'));button.onclick=()=>focusNode(position.id,false);
    button.onkeydown=event=>{
      let target=null;const subs=children.get(position.id);
      if(event.key==='ArrowDown'){if(subs.length){collapsed.delete(position.id);target=subs[0];}}
      else if(event.key==='ArrowUp')target=node.parent_id;
      else if(event.key==='ArrowRight'){if(collapsed.has(position.id)){collapsed.delete(position.id);renderTree();target=position.id;}else target=subs[0];}
      else if(event.key==='ArrowLeft'){if(subs.length&&!collapsed.has(position.id)){collapsed.add(position.id);renderTree();target=position.id;}else target=node.parent_id;}
      else if(event.key==='Home')target=graphLayout.roots[0];
      if(target){event.preventDefault();focusNode(target);[...$('tree-nodes').querySelectorAll('.node-main')].find(item=>item.dataset.nodeId===target)?.focus();}
    };
    const bottom=el('div',undefined,'node-bottom');bottom.append(el('span',`${nodeReports(position.id).length} 份【研究报告】 · ${nodeTasks(position.id).length} 【任务】 · ${node.open_gaps.length} 未决`));
    const subs=children.get(position.id);if(subs.length){const toggle=el('button',collapsed.has(position.id)?`展开 ${subs.length}`:'收起');toggle.type='button';toggle.setAttribute('aria-expanded',String(!collapsed.has(position.id)));toggle.setAttribute('aria-label',(collapsed.has(position.id)?'展开':'收起')+node.title+'的下级');toggle.onclick=()=>{if(collapsed.has(position.id))collapsed.delete(position.id);else {collapsed.add(position.id);if(selected&&ancestors(selected).includes(position.id)){selected=position.id;showNode(position.id);}}renderTree();};bottom.append(toggle);}
    box.append(button,bottom);$('tree-nodes').append(box);
  }
  Object.assign($('graph').style,{width:graphLayout.width+'px',height:graphLayout.height+'px'});setScale(scale);renderEdges();renderOutline();
  if(focusedNode){const target=positions.has(focusedNode)?focusedNode:ancestors(focusedNode).reverse().find(id=>positions.has(id));[...$('tree-nodes').querySelectorAll('.node-main')].find(button=>button.dataset.nodeId===target)?.focus({preventScroll:true});}
}
function renderOutline(){
  $('outline').replaceChildren();
  for(const position of graphLayout.nodes){const button=el('button',byId.get(position.id).title,'outline-entry');button.style.paddingLeft=(position.depth*14+8)+'px';button.classList.toggle('selected',position.id===selected);button.onclick=()=>focusNode(position.id);$('outline').append(button);}
}
function section(title){const node=el('div',undefined,'section-box');node.append(el('h3',title));$('details').append(node);return node;}
function field(parent,title,text){parent.append(el('h3',title),el('pre',text||'尚未记录'));}
function jump(id,label){const button=el('button',label||byId.get(id)?.title||id);button.onclick=()=>focusNode(id);return button;}
function addReport(parent,report){const row=el('div',undefined,'row');row.append(el('strong',report.title),el('p'));row.lastChild.append(fileLink(report.path,'打开【研究报告】'));const refs=el('p','关联节点：');for(const id of report.nodes)refs.append(jump(id),' ');row.append(refs);for(const source of data.sources.filter(item=>report.source_refs.includes(item.id))){const button=el('button',source.title);button.onclick=()=>showSource(source);row.append(button,' ');}parent.append(row);}
function addNote(parent,note){const row=el('div',undefined,'row');row.append(el('strong',note.title),el('span',statusLabels[note.status],'pill'),el('pre',note.text||'打开【研究思路记录】查看内容。'));if(note.excerpt_only)row.append(el('small','这里只显示摘要，原文完整保留。'));row.append(el('p'));row.lastChild.append(fileLink(note.path,'打开【研究思路记录】'));parent.append(row);}
function addSource(parent,source){const button=el('button',undefined,'item-card source-card');const location=source.storage.location;button.append(el('strong',source.title),el('small','原位置：'+(typeof location==='string'?location:(location?JSON.stringify(location):'尚未登记'))));button.onclick=()=>showSource(source);parent.append(button);}
function showTransfer(parent, t) {
  const row=el('div',undefined,'row');
  parent.append(row);
  if(t.kind==='unreadable'){row.append(el('small','无法读取接收记录 · '+t.key.slice(0,10),'notice'));return;}
  const incoming=t.kind==='assignment';
  const status=incoming?(t.local?'已建立本地执行任务':'待审阅委派'):(t.report?'已归档':'成果待审阅');
  const link={independent:'独立提出',matched:'委派关系已核对','needs-review':'旧编号待核对',mismatch:'身份冲突，待核对'};
  row.append(el('strong',t.title),el('span',status,'pill'),
    el('p',(incoming?'下发':'回传')+' · '+t.task+' · '+t.key.slice(0,10)+(t.local?' → 本地 '+t.local:'')+(link[t.status]?' · '+link[t.status]:'')));
  if(t.inputs.length)row.append(el('p',(incoming?'输入文件':'随附材料')+' · '+t.inputs.join('、')));
  row.append(fileLink(t.directory+'/task.json','查看任务说明'));
  if(!incoming)row.append(' ',fileLink(t.directory+'/report.md','查看回传报告'));
  if(t.report)row.append(' ',fileLink(data.reports.find(r=>r.id===t.report)?.path,'查看已归档版本'));
}
function addTask(parent,item,priority){
  const record=data.task_records.find(task=>task.id===item.task_id),row=el('div',undefined,'row');
  row.append(el('strong',record?.title||item.task_id),el('p',`${priority==='high'?'高优先级':'低优先级'} · ${taskLabels[item.status]||item.status}`));
  for(const ref of record?.content.research_tree_refs||[])row.append(jump(ref.node_id),' ');
  if(record?.assignment)row.append(el('p','受委派 · 来源任务 '+record.assignment.task_id));
  for(const t of data.transfers||[])if(t.local===item.task_id)showTransfer(row,t);
  const paths=data.task_files[item.task_id];
  if(paths===null){
    row.append(el('small',`原编号「${item.task_id}」无法用于【任务区】目录。已保留【任务】记录，未读取工作文件。`,'notice'));
  }else if(paths?.length){
    for(const name of paths)row.append(' ',fileLink('work/explorations/'+item.task_id+'/'+name,name==='task.md'?'【任务】约定':'【任务】报告'));
  }else{
    row.append(el('small','【任务区】尚未创建'));
  }
  parent.append(row);
}
function taskRows(parent,ids=null){let count=0;for(const [priority,items]of Object.entries(data.tasks))for(const item of items)if(!ids||ids.has(item.task_id)){addTask(parent,item,priority);count++;}if(!count)parent.append(el('p','暂无关联【任务】。','muted'));}
function showNode(id){
  const node=byId.get(id);$('details').replaceChildren(el('p',ancestors(id).map(key=>byId.get(key).title).join(' / '),'breadcrumb'),el('h2',node.title));
  const info=el('div',undefined,'node-info'),left=el('div'),right=el('div');field(left,'研究问题',node.question);field(left,'用户想法与判断理由',(node.user_ideas||[]).map(idea=>(ideaLabels[idea.status]||idea.status)+' · '+idea.text).join('\n'));field(right,'证据判断',node.evidence_assessment);field(right,'未决问题',node.open_gaps.join('\n'));info.append(left,right);$('details').append(info);
  const links=section('研究对象之间的联系');if(node.parent_id)links.append('上级对象 ',jump(node.parent_id),' ');for(const dep of node.depends_on)links.append('前置节点 ',jump(dep),' ');for(const child of children.get(id))links.append('下级对象 ',jump(child),' ');if(!links.querySelector('button'))links.append(el('p','当前没有关联的上级、下级或前置节点。','muted'));
  const reports=section('【研究报告】');for(const report of nodeReports(id))addReport(reports,report);if(!nodeReports(id).length)reports.append(el('p','暂无已【归档】的【研究报告】。','muted'));
  const notes=section('关联的【研究思路记录】 · 原文保留');for(const note of nodeNotes(id))addNote(notes,note);if(!nodeNotes(id).length)notes.append(el('p','暂无关联【研究思路记录】。','muted'));
  const tasks=section('关联【任务】');taskRows(tasks,new Set(nodeTasks(id).map(task=>task.id)));
  const sources=section('【原始材料】 · 沿报告与登记引用回查');for(const source of nodeSources(id))addSource(sources,source);if(!nodeSources(id).length)sources.append(el('p','暂无已登记的关联材料。','muted'));
  $('details').append(el('p'));$('details').lastChild.append(fileLink('records/store.json','查看【研究节点】对应的【正式记录】'));
}
function showSource(source){
  $('details').replaceChildren(el('h2',source.title));field($('details'),'【原始材料】登记项目',source.storage.project_id);field($('details'),'原始位置',typeof source.storage.location==='string'?source.storage.location:(source.storage.location?JSON.stringify(source.storage.location):'尚未登记'));
  const reports=section('引用它的【研究报告】');for(const report of data.reports.filter(item=>source.reports.includes(item.id)))addReport(reports,report);
  const refs=section('相关【研究节点】');for(const id of source.nodes)refs.append(jump(id),' ');
  const original=source.storage.location;if(typeof original==='string'&&!original.startsWith('/')&&!original.split('/').includes('..'))$('details').append(fileLink(original,'打开登记的原始位置'));
  for(const text of source.texts||[]){const detail=el('details');detail.append(el('summary',text.path),el('pre',text.text||'未载入正文'));$('details').append(detail);}
  $('details').append(el('p'));$('details').lastChild.append(fileLink('sources/registry.json','查看来源登记'));
  // Keep every linked branch visible; references remain many-to-many.
  for(const id of source.nodes)reveal(id);renderTree();
  for(const card of $('tree-nodes').children)card.classList.toggle('related',source.nodes.includes(card.dataset.nodeId));
}
$('node-search').oninput=()=>{
  const query=normal($('node-search').value.trim());treeMatches=new Set();$('node-results').replaceChildren();
  if(query){for(const node of nodes)if(normal([node.title,node.question,...node.open_gaps,...(node.user_ideas||[]).map(idea=>idea.text)].join('\n')).includes(query)){treeMatches.add(node.node_id);reveal(node.node_id);$('node-results').append(jump(node.node_id));}$('node-results').prepend(el('span',`找到 ${treeMatches.size} 个节点。`));}
  renderTree();
};
function renderMaterials(){const query=normal($('material-search').value.trim());$('materials').replaceChildren();const matches=data.sources.filter(source=>!query||source.searchable.includes(query));for(const source of matches)addSource($('materials'),source);$('material-status').textContent=`当前${data.material_text_included?'登记信息与已授权正文':'登记信息'}范围内 ${matches.length} / ${data.sources.length} 份材料。`;}
$('material-search').oninput=renderMaterials;$('clear-materials').onclick=()=>{$('material-search').value='';renderMaterials();};renderMaterials();
$('expand-all').onclick=()=>{collapsed.clear();renderTree();fitTree();};
$('collapse-all').onclick=()=>{for(const node of nodes)if(children.get(node.node_id).length)collapsed.add(node.node_id);if(selected){selected=ancestors(selected)[0];showNode(selected);}renderTree();fitTree();};
$('zoom-in').onclick=()=>setScale(scale*1.25);$('zoom-out').onclick=()=>setScale(scale/1.25);$('fit').onclick=fitTree;$('dependencies').onchange=renderEdges;
let drag=null;
$('viewport').onpointerdown=event=>{if(event.button!==0||event.target.closest('button,a')||event.pointerType==='touch')return;drag={x:event.clientX,y:event.clientY,left:$('viewport').scrollLeft,top:$('viewport').scrollTop};$('viewport').setPointerCapture(event.pointerId);$('viewport').classList.add('dragging');};
$('viewport').onpointermove=event=>{if(drag){$('viewport').scrollLeft=drag.left+drag.x-event.clientX;$('viewport').scrollTop=drag.top+drag.y-event.clientY;}};
function endDrag(){drag=null;$('viewport').classList.remove('dragging');}$('viewport').onpointerup=endDrag;$('viewport').onpointercancel=endDrag;
if(data.transfers?.length){
  $('transfer-panel').hidden=false;
  for(const t of data.transfers)showTransfer($('transfer-list'),t);
}
taskRows($('tasks'));
for(const report of data.reports.filter(item=>!item.nodes.length))addReport($('unassigned'),report);
for(const note of data.discussions.filter(item=>!item.nodes.length))addNote($('unassigned'),note);
if(!$('unassigned').children.length)$('unassigned').append(el('p','暂无未关联【研究节点】的【研究报告】或【研究思路记录】。','muted'));
$('commentary').textContent=data.commentary.text||'可在 project-commentary.md 中记录这个项目为什么采用当前研究结构、各节点的含义，以及讨论后形成的理解。人工写入的内容会继续保留。';
$('commentary-state').textContent=data.commentary.path?(data.commentary.needs_review?'项目内容、框架版本或说明发生变化，请复核这份说明。':'已按当前项目与框架版本核对。'):'可以补充项目专用的说明。';
if(data.commentary.needs_review)$('commentary-state').className='notice';if(data.commentary.path)$('commentary-link').append(fileLink(data.commentary.path,'打开项目说明'));
for(const review of data.reviews){const detail=el('details');detail.dataset.reviewId=review.id;detail.append(el('summary',review.title+' · 全文（展开阅读）'),el('pre',review.content.proposal),el('p','本轮接受处理的记录：'+review.content.discussions.map(item=>item.id).join('、')),fileLink('records/store.json','查看正式整理记录 · '+review.id));$('reviews').append(detail);}if(!data.reviews.length)$('reviews').append(el('p','暂无已接受的【集中整理】。'));
$('coverage').append(el('p',data.material_text_included?'本页包含明确登记的 UTF-8 材料正文快照，并按文件和总预算报告覆盖缺口。':'本页材料检索覆盖登记信息，尚未载入【原始材料】和【研究报告】正文。'));
for(const item of [...data.coverage.not_searched,...data.display_coverage.not_searched])$('coverage').append(el('p',`${item.scope} · ${item.reason}`,'muted'));
if(!nodes.length){$('empty-tree').hidden=false;$('empty-tree').textContent='尚未确认【研究树】。先与用户讨论研究对象、组成和关系，再将接受的内容写入项目记录。已有【任务】可以继续使用。';$('space').hidden=true;}
renderTree();
if(nodes.length && graphLayout)focusNode(graphLayout.roots[0],false);
requestAnimationFrame(fitTree);

window.addEventListener('resize',fitTree);

const toolLabels={candidate:'候选，待第一次审核',selected:'已选择，待整理',organizing:'整理中，待最终审核',staged:'最终审核通过，待项目提交',deferred:'用户暂缓',archived:'已入库'};
for(const item of [...(data.tools?.pending||[]),...(data.tools?.archived||[])]){
  const row=el('div',undefined,'row');row.append(el('strong',item.title),el('span',toolLabels[item.status]||item.status,'pill'),el('p',item.purpose));
  const choice=item.selection||item;row.append(el('p',`${choice.value==='reference'?'参考用途':choice.value==='reusable'?'复用用途':'价值待用户选择'} · ${choice.destination==='total'?'【共用工具库】':choice.destination==='child'?'【项目工具库】':'归属待用户选择'}`));
  row.append(el('p',`验证 ${item.validation.status} · ${item.validation.summary}`),fileLink(item.path,'查看【工具】记录'));$('project-tools').append(row);
}
for(const item of data.tools?.unreadable||[])$('project-tools').append(el('p',item.task_id+' · 目录未读取：'+item.error,'notice'));
if(!$('project-tools').children.length)$('project-tools').append(el('p','暂无已登记的【候选工具】或已入库的项目【工具】。','muted'));
