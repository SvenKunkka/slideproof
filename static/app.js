'use strict';
const $ = id => document.getElementById(id);
const node = (tag, text) => {const el = document.createElement(tag); el.textContent = text; return el};
const option = (value,text) => new Option(text,value);
let config, project, page=0, lang, rid, panel, selectedFile, timer, epoch=0, dirty=false, saving=false, sizeEdited=false;
let currentRows={}, boxes={}, baseBox, baseVersion, previewKey='', fieldVersion, previewRequest=0;
const cache=new Map(), inflight=new Map();
const display = k => k==='source'?'原文':config.names[k];
const endpoint = () => '/api/p/'+project.id;
function error(message){$('alert').textContent=message||''; $('alert').hidden=!message}
async function api(path, opts={}){
  const res=await fetch(path,opts);
  if(!res.ok){let m; try{m=(await res.json()).error}catch{} throw Error(m||'本机服务暂时无响应，请重试。')}
  return res.json();
}
const post = obj => ({method:'POST',headers:{'Content-Type':'application/json','X-Slideproof':'local'},body:JSON.stringify(obj)});
function run(fn){return async e=>{try{error('');await fn(e)}catch(ex){error(ex.message)}}}
function setTargets(keep=[]){
  const src=$('source').value, dest=config.routes[src];
  $('targets').replaceChildren();
  const retained=keep.filter(x=>dest[x]);
  if(!retained.length){const first=src==='en'?'zh':'en';if(dest[first])retained.push(first)}
  Object.keys(dest).forEach(k=>{
    const l=node('label',''); l.className='choice';const box=document.createElement('input');box.type='checkbox';box.value=k;box.checked=retained.includes(k);
    const via=dest[k].length>1?' · 经英语':'';
    l.title=(config.engines?.[src]?.[k]||'OPUS-MT')+via; l.append(box,document.createTextNode(display(k)+via));$('targets').append(l);
    box.onchange=run(async()=>{describeEngines();if(selectedFile&&targets().length)await importFile()});
  });
  describeEngines();
}
function describeEngines(){
  const src=$('source').value;
  $('engineNames').textContent=targets().map(k=>display(k)+' · '+config.engines[src][k]).join('，');
}
const targets=()=>Array.from($('targets').querySelectorAll(':checked'),e=>e.value);
async function importFile(){
  if(!selectedFile)return;
  if(!targets().length){$('importStatus').textContent='请选择至少一种目标语言，选定后自动开始。';return}
  const form=new FormData();form.set('file',selectedFile);form.set('source',$('source').value);form.set('terms',$('terms').value);
  targets().forEach(t=>form.append('targets',t));const wrapper=document.querySelector('.importer');if(wrapper.inert)return;wrapper.inert=true;
  $('importStatus').textContent='正在读取原稿、检查部件并建立工程…';
  try{const r=await api('/api/projects',{method:'POST',headers:{'X-Slideproof':'local'},body:form});location.hash=r.id;await openProject(r.id)}
  finally{selectedFile=null;$('file').value='';$('fileLabel').textContent='选择或拖入演示文稿';wrapper.inert=false;$('importStatus').textContent='选定语言后，上传即开始本机翻译。'}
}
async function fileChosen(f){if(!f)return;selectedFile=f;$('fileLabel').textContent=f.name;await importFile()}
async function home(){
  epoch++;clearTimeout(timer);project=null;previewKey='';dirty=false;
  $('editor').hidden=true;$('home').hidden=false;
  const rows=await api('/api/projects');$('recent').replaceChildren();
  if(!rows.length){const p=node('p','还没有工程。导入后可以从这里继续审校。');p.className='empty';$('recent').append(p)}
  for(const row of rows){const b=node('button','');b.className='recentItem';b.append(node('span',row.name),node('small',display(row.source)+' → '+JSON.parse(row.targets).map(display).join(' / ')));b.onclick=run(async()=>{location.hash=row.id;await openProject(row.id)});$('recent').append(b)}
}
let opening;
async function openProject(pid){
  if(opening===pid || project?.id===pid)return;
  opening=pid;
  try{
    const p=await api('/api/p/'+pid);project=p;page=0;lang=p.targets[0];rid=null;dirty=false;
    $('home').hidden=true;$('editor').hidden=false;$('projectName').textContent=p.name;$('original').href=endpoint()+'/original';
    $('exportLang').replaceChildren(...p.targets.map(k=>option(k,display(k))));
    $('pageSelect').replaceChildren(...p.model.pages.map((_,i)=>option(i,(i+1)+' / '+p.model.pages.length)));
    $('pageList').replaceChildren();
    p.model.pages.forEach((pg,i)=>{const b=node('button','');b.className='pg';b.append(node('b','第 '+(i+1)+' 页'),node('span',pg.objects[0]?.paragraphs[0]?.source||'图形页'));b.onclick=run(()=>changePage(i));$('pageList').append(b)});
    $('tabs').replaceChildren();for(const k of ['source',...p.targets]){const b=node('button',display(k));b.dataset.lang=k;b.onclick=run(()=>changeLang(k));$('tabs').append(b)}
    const m=p.model;$('stage').style.aspectRatio=m.width+' / '+m.height;
    $('dimensions').textContent=m.width+' × '+m.height+' pt';
    const cov=Object.entries(m.coverage).map(([k,v])=>k+' '+v).join('，');
    $('coverage').textContent=(cov?cov+'。':'')+'图片内文字、图表标签、组合图形、母版和备注按原稿保留。混合字形与溢出提示请对照预览核实。';
    await enter();
  }finally{opening=null}
}
async function ensureSaved(){if(saving)throw Error('正在保存，请稍候。');if(dirty)await save()}
async function changePage(i){await ensureSaved();page=i;rid=null;await enter()}
async function changeLang(k){await ensureSaved();lang=k;if(k!=='source')$('exportLang').value=k;await enter()}
function entries(){return project.model.pages[page].objects.flatMap(o=>o.paragraphs.map(p=>({o,p})))}
function selectEntry(){return entries().find(v=>v.p.id===rid)}
function updateProgress(counts){
  project.counts=counts;
  const dest=lang==='source'?$('exportLang').value:lang;
  const tally=Object.fromEntries(counts.filter(x=>x.lang===dest).map(x=>[x.state,x.n]));
  const ready=(tally.done||0)+(tally.reviewed||0),total=project.model.segments;
  $('meter').max=Math.max(total,1);$('meter').value=total?ready:1;
  const engine=config.engines?.[project.source]?.[dest]||'OPUS-MT';
  $('progress').textContent=display(dest)+' · '+engine+' · 已完成 '+ready+' / '+total+' 段，已审 '+(tally.reviewed||0)+' 段'+(tally.error?'，失败 '+tally.error+' 段':'');
  if(!total)$('progress').textContent='此稿没有可译的原生段落，导出将保留原稿内容。';
  const exp=$('exportLang').value;
  const waiting=counts.some(x=>x.lang===exp&&['pending','running','error'].includes(x.state)&&x.n);
  $('pptx').disabled=$('pdf').disabled=waiting;
}
async function enter(){
  const my=++epoch;clearTimeout(timer);dirty=false;fieldVersion=null;previewKey='';
  $('pageSelect').value=page;
  [...$('pageList').children].forEach((b,i)=>b.setAttribute('aria-current',i===page));
  [...$('tabs').children].forEach(b=>b.setAttribute('aria-pressed',b.dataset.lang===lang));
  $('retryPage').hidden=lang==='source';
  const items=entries();
  if(!items.some(e=>e.p.id===rid))rid=items[0]?.p.id;
  $('paragraph').replaceChildren(...items.map(({o,p})=>option(p.id,o.label+' · '+p.source.slice(0,25))));
  $('paragraph').value=rid||'';$('raster').removeAttribute('src');$('hotspots').replaceChildren();$('form').hidden=true;
  $('previewStatus').textContent='正在准备当前页…';$('emptyInfo').textContent=items.length?'':'此页没有可译的原生段落。';
  await refresh(my);
}
async function refresh(my=epoch){
  clearTimeout(timer);
  try{
    const result=await api(endpoint()+'/'+lang+'/'+page);
    if(my!==epoch)return;
    currentRows=result.rows;boxes=result.boxes;
    $('locateError').hidden=!result.firstError;
    if(result.firstError)$('locateError').onclick=run(async()=>{await ensureSaved();page=result.firstError.page;rid=result.firstError.id;await enter()});
    updateProgress(result.counts);
    const pagePending=Object.values(currentRows).some(r=>['pending','running'].includes(r.state));
    const ver=(currentRows[rid]?.version??0)+':'+(currentRows[rid]?.state||'source')+':'+rid;
    if(!dirty&&fieldVersion!==ver){fieldVersion=ver;fillPanel()}
    hotspots();const visualLang=pagePending?'source':lang;
    const sig=signature(visualLang,currentRows,boxes);const thisBase=endpoint(),thisPage=page;
    if(sig!==previewKey){previewKey=sig;showPreview(thisBase,visualLang,thisPage,sig,my,pagePending?'原稿排版 · 本页翻译中':'原生排版预览')}
    if(result.counts.some(x=>['pending','running'].includes(x.state))){
      timer=setTimeout(()=>refresh(my).catch(ex=>error(ex.message)),pagePending?700:1300);
    }else{
      for(const other of ['source',...project.targets].filter(x=>x!==lang)){
        warm(thisBase,other,thisPage,my).catch(()=>{});
      }
    }
  }catch(ex){if(my===epoch){error(ex.message);timer=setTimeout(()=>refresh(my),3500)}}
}
function signature(language,rows,layout){
  return language==='source'?'original':JSON.stringify([Object.values(rows).map(r=>[r.id,r.version,r.state==='reviewed'||r.state==='done']),layout]);
}
async function imageURL(base,l,n,sig){
  const path=base+'/'+l+'/'+n+'/preview.png',key=path+'|'+sig;
  if(cache.has(key))return cache.get(key);
  if(inflight.has(key))return inflight.get(key);
  const pending=(async()=>{
    const version=Array.from(sig).reduce((h,c)=>Math.imul(h,31)+c.charCodeAt(0)|0,0);
    const load=async()=>{
      const res=await fetch(path+'?v='+version,{cache:'no-store'});
      if(!res.ok){let msg;try{msg=(await res.json()).error}catch{}throw Error(msg||'预览未完成，请重试。')}
      return res.blob();
    };
    let data;
    try{data=await load()}catch(ex){
      if(!(ex instanceof TypeError))throw ex;
      await new Promise(done=>setTimeout(done,250));data=await load();
    }
    const url=URL.createObjectURL(data);cache.set(key,url);
    if(cache.size>24){const first=cache.keys().next().value;URL.revokeObjectURL(cache.get(first));cache.delete(first)}
    return url;
  })();
  inflight.set(key,pending);try{return await pending}finally{inflight.delete(key)}
}
async function warm(base,l,n,my){
  const result=l==='source'?{rows:{},boxes:{}}:await api(base+'/'+l+'/'+n);
  if(my===epoch)await imageURL(base,l,n,signature(l,result.rows,result.boxes));
}
async function showPreview(base,l,n,sig,my,caption='原生排版预览'){
  const seq=++previewRequest;
  $('previewStatus').textContent='正在排版…';
  try{const url=await imageURL(base,l,n,sig);if(my!==epoch||seq!==previewRequest)return;
    $('raster').src=url;$('previewStatus').textContent=caption;
  }catch(ex){if(my===epoch&&seq===previewRequest){
    $('previewStatus').replaceChildren(document.createTextNode('预览失败 '));
    const b=node('button','重新排版');b.onclick=()=>showPreview(base,l,n,sig,my,caption);$('previewStatus').append(b);error(ex.message)
  }}
}
function fillPanel(){
  panel=selectEntry();$('form').hidden=!panel;if(!panel)return;
  const {o,p}=panel,row=currentRows[rid],source=lang==='source',working=row&&['running','pending'].includes(row.state);
  baseVersion=row?.version;baseBox=boxes[page+'.'+o.key]||o.box;sizeEdited=false;
  $('originalText').textContent=p.source;$('translated').value=row?.text??'';
  $('fontSize').value=row?.size??p.size;
  ['x','y','w','h'].forEach((id,i)=>$(id).value=baseBox[i]);
  $('geometry').hidden=!o.movable;$('targetLabel').hidden=$('settings').hidden=$('save').hidden=$('retryOne').hidden=source;
  $('objectHint').textContent=source?'切换目标语言后可以修改此段。':(o.movable?'位置与尺寸使用幻灯片点数（pt）。':'表格保留原生网格，可修改单元格文字与字号。');
  $('segmentStatus').textContent=source?'':row?.error||({pending:'等待本机翻译',running:'本机翻译中',reviewed:'已人工审定',done:'机器译文，待审校'}[row?.state]||'');
  $('save').disabled=working;$('translated').disabled=$('fontSize').disabled=!!working;
  $('retryOne').disabled=working||row?.state==='reviewed';
}
function estimate(o,box){
  const ctx=estimate.ctx||=document.createElement('canvas').getContext('2d');
  let total=0;const width=Math.max(1,box[2]-7);
  for(const p of o.paragraphs){
    const row=currentRows[p.id], size=dirty&&rid===p.id?Number($('fontSize').value)||p.size:row?.size??p.size;
    let text=lang==='source'?p.source:(row&&['reviewed','done'].includes(row.state)?row.text:p.source);
    if(dirty&&p.id===rid)text=$('translated').value;
    ctx.font=size+'px Arial, "PingFang SC", sans-serif';
    for(const line of text.split('\n')){
      let used=0,lines=1;
      for(const tok of line.match(/[A-Za-z0-9.,/+%_-]+(?:[ \u00a0](?:mm|kg|mAh|cm|Hz)\b)?|./gu)||[]){
        const w=ctx.measureText(tok).width;
        if(used&&used+w>width){lines++;used=0}
        if(w>width+2)return true;used+=w;
      }
      total+=lines*size*1.08;
    }
  }
  return total>box[3]+2||box[0]<-.5||box[1]<-.5||box[0]+box[2]>project.model.width+.5||box[1]+box[3]>project.model.height+.5;
}
function hotspots(){
  const spots=$('hotspots');spots.replaceChildren();
  let risks=0;
  for(const o of project.model.pages[page].objects){
    let box=boxes[page+'.'+o.key]||o.box;
    if(dirty&&panel?.o.key===o.key&&o.movable){const draft=['x','y','w','h'].map(id=>Number($(id).value));if(draft.every(Number.isFinite))box=draft}
    const danger=estimate(o,box);if(danger)risks++;
    const b=node('button','');b.className='hot'+(o.paragraphs.some(p=>p.id===rid)?' sel':'')+(danger?' over':'');
    b.title=o.label+(danger?' · 可能溢出':'');b.setAttribute('aria-label',b.title);
    const m=project.model;b.style.left=100*box[0]/m.width+'%';b.style.top=100*box[1]/m.height+'%';b.style.width=100*box[2]/m.width+'%';b.style.height=100*box[3]/m.height+'%';
    b.onclick=run(()=>pick(o.paragraphs[0].id));spots.append(b);
  }
  $('dimensions').textContent=project.model.width+' × '+project.model.height+' pt'+(risks?' · 橙框 '+risks+' 处可能溢出':'');
}
async function pick(id){
  if(id===rid)return;await ensureSaved();rid=id;$('paragraph').value=id;fieldVersion=null;fillPanel();hotspots()
}
async function save(reload=true){
  if(!panel||lang==='source')return;
  const row=currentRows[rid], size=Number($('fontSize').value);
  if(!$('fontSize').value || size<1||size>400)throw Error('请输入 1–400 pt 的有效字号。');
  const payload={id:rid,version:baseVersion,text:$('translated').value,size:sizeEdited||size!==(row.size??panel.p.size)?size:row.size};
  if(panel.o.movable){
    const box=['x','y','w','h'].map(id=>$(id).value===''?NaN:Number($(id).value));
    if(!box.every(Number.isFinite)||Math.min(...box.slice(2))<1)throw Error('请输入有效坐标和大于等于 1 pt 的尺寸。');
    if(JSON.stringify(box)!==JSON.stringify(baseBox)){payload.box=box;payload.baseBox=baseBox}
  }
  saving=true;
  try{
    await api(endpoint()+'/'+lang+'/edit',post(payload));dirty=false;fieldVersion=null;
    if(reload)await refresh();
  }finally{saving=false}
}
function markDirty(event){if(!panel||lang==='source')return;dirty=true;if(event.target.id==='fontSize')sizeEdited=true;$('segmentStatus').textContent='修改待保存';hotspots()}
async function retry(single){
  await ensureSaved();const result=await api(endpoint()+'/'+lang+'/'+page+'/retry',post(single?{id:rid}:{}));await refresh();
  if(!result.queued)$('segmentStatus').textContent='没有可重译的未审段落。';
}
async function download(fmt){
  await ensureSaved();const k=$('exportLang').value, btn=$(fmt);btn.disabled=true;
  const previous=btn.textContent;btn.textContent='生成中…';
  try{const r=await fetch(endpoint()+'/'+k+'/export/'+fmt);
    if(!r.ok)throw Error((await r.json()).error);
    const url=URL.createObjectURL(await r.blob());const a=node('a','');a.href=url;a.download=project.name.replace(/\.[^.]+$/,'')+'-'+k+'.'+fmt;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
  }finally{btn.textContent=previous;updateProgress(project.counts)}
}
async function start(){
  config=await api('/api/info');Object.keys(config.names).forEach(k=>$('source').add(option(k,display(k))));
  $('source').value='zh';setTargets();
  $('source').onchange=run(async()=>{setTargets(targets());if(selectedFile)await importFile()});$('choose').onclick=run(async()=>{if(selectedFile)await importFile();else $('file').click()});
  $('file').onchange=run(()=>fileChosen($('file').files[0]));
  for(const type of ['dragover','dragleave','drop'])$('drop').addEventListener(type,run(async e=>{e.preventDefault();$('drop').classList.toggle('drag',type==='dragover');if(type==='drop')await fileChosen(e.dataTransfer.files[0])}));
  $('pageSelect').onchange=run(()=>changePage(Number($('pageSelect').value)));$('paragraph').onchange=run(()=>pick($('paragraph').value));
  $('save').onclick=run(()=>save());$('retryOne').onclick=run(()=>retry(true));$('retryPage').onclick=run(()=>retry(false));
  for(const id of ['translated','fontSize','x','y','w','h'])$(id).oninput=markDirty;
  $('exportLang').onchange=()=>updateProgress(project.counts);for(const fmt of ['pptx','pdf'])$(fmt).onclick=run(()=>download(fmt));
  const goHome=run(async()=>{await ensureSaved();location.hash='';await home()});$('back').onclick=$('homeLink').onclick=goHome;
  window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
  window.onhashchange=run(async()=>{await ensureSaved();if(location.hash.length>1)await openProject(location.hash.slice(1));else await home()});
  if(location.hash.length>1)await openProject(location.hash.slice(1));else await home();
}
start().catch(ex=>error(ex.message));

