const el = id => document.getElementById(id)
const page = location.pathname.slice(1)
el(page).hidden = false
document.querySelector('nav a:not(.brand)[href="'+location.pathname+'"]').setAttribute('aria-current','page')
const stages = [
 ['PDF datasheets','File validation','M5 2h10l4 4v16H5z M14 2v6h5 M8 12h8 M8 16h5','Check the file signature, size, page count and readable text. Reject password-protected files and flag unsupported scans.'],
 ['Extract','pdfplumber','M3 4h18v16H3z M3 9h18 M3 14h18 M10 9v11','Read the product name and introduction, then extract the specification table on each page. Keep the source filename and original page number.'],
 ['Normalize','Python rules','M4 6h16M4 12h16M4 18h16M8 4v4M16 10v4M10 16v4','Check for duplicate attributes and reversed ranges. Convert MB and TB to GB and split ranges into numeric bounds. Keep missing values distinct from zero.'],
 ['Excel catalog','openpyxl','M4 3h16v18H4z M4 9h16M4 15h16M12 9v12','Group products by device type, falling back to partner affiliation. Each row keeps a JSON record of the raw values and pages. The standalone ingestion demo ends here.'],
 ['SQLite','Validated import','M4 6a8 3 0 1 0 16 0a8 3 0 1 0-16 0M4 6v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0','The database import checks Excel cells against the JSON record. Each product ID links to its specifications. Changed products get a new active version.'],
 ['Question','Customer or Sales','M3 4h18v13H9l-6 4zM7 9h10M7 13h6','A customer can describe their requirements without finding and uploading datasheets. The chat includes up to six prior exchanges for follow-ups.'],
 ['Gemini','Select a lookup','M12 2l3 7 7 3-7 3-3 7-3-7-7-3 7-3z','Gemini chooses whether to call the retrieval tool and which fields to request. It receives the catalog vocabulary and can ask for additional evidence.'],
 ['Retrieve','Active SQLite rows','M17 10a7 7 0 1 0-14 0a7 7 0 1 0 14 0M15 15l6 6','Search the active catalog by name or keywords. Apply strict numeric and text filters. Return the requested specifications with a source reference for each page.'],
 ['Answer','Gemini synthesis','M4 5h16v14H4zM8 12l3 3 5-6','Gemini uses the retrieved evidence to answer. After four lookup rounds, the final round disables tools. Missing evidence should lead to an explicit qualification.'],
 ['Verify','Source pages','M5 3h14v18l-7-4-7 4zM9 10l2 2 4-5','Open a numbered citation to check the exact datasheet page. The interface validates reference IDs. A reviewer still needs to check that the page supports the claim.']
]
function chart(){
 let index=0
 const nodes=stages.map(([name,sub,path],i)=>{
  const button=document.createElement('button')
  button.innerHTML='<svg viewBox="0 0 24 24"><path d="'+path+'"/></svg><b>'+name+'</b><span>'+sub+'</span>'
  button.onclick=()=>show(i)
  el(i<5?'pipeline':'agentFlow').append(button)
  return button
 })
 function show(i){
  index=i
  nodes.forEach((n,j)=>n.setAttribute('aria-pressed',i===j))
  el('detail').innerHTML='<h2>'+stages[i][0]+'</h2><p>'+stages[i][3]+'</p>'
  el('step').textContent=(i+1)+' / '+nodes.length
  el('prev').disabled=i===0
  el('next').disabled=i===nodes.length-1
 }
 el('prev').onclick=()=>show(index-1)
 el('next').onclick=()=>show(index+1)
 document.onkeydown=e=>{
  if(e.key==='ArrowRight' && index<9)show(index+1)
  if(e.key==='ArrowLeft' && index>0)show(index-1)
 }
 show(0)
}
function ingestion(){
 let selected=[],url,busy=false
 const output=el('output'), run=el('run'), download=el('download'), drop=el('drop')
 const empty=output.innerHTML
 function row(parent,...values){
  const line=document.createElement('div')
  line.className='row'
  for(const v of values){
   const cell=document.createElement('span')
   cell.textContent=v
   line.append(cell)
  }
  parent.append(line)
 }
 function lock(value,status){
  busy=value
  el('status').textContent=status
  el('status').classList.toggle('busy',value)
  drop.disabled=el('sample').disabled=value
  run.disabled=value||!selected.length
 }
 function clear(){
  if(url)URL.revokeObjectURL(url)
  download.hidden=true
  output.innerHTML=empty
 }
 function choose(files){
  clear()
  selected=Array.from(files)
  el('list').replaceChildren()
  for(const f of selected)row(el('list'),f.name)
  run.textContent='Run ingestion · '+selected.length+' PDFs →'
  lock(false,'Ready')
 }
 function fail(error){
  output.textContent=error.message
  lock(false,'Check input')
 }
 drop.onclick=()=>el('files').click()
 el('files').onchange=e=>{choose(e.target.files);e.target.value=''}
 document.ondragover=e=>e.preventDefault()
 document.ondrop=e=>{e.preventDefault();if(!busy && e.dataTransfer.files.length)choose(e.dataTransfer.files)}
 el('sample').onclick=async()=>{
  lock(true,'Loading PDFs…')
  try{
   const names=await (await fetch('/demo/datasheets')).json()
   if(!names.length)throw Error('No local datasheets found. Choose PDFs above.')
   choose(await Promise.all(names.map(async name=>{
    const res=await fetch('/datasheets/'+encodeURIComponent(name))
    if(!res.ok)throw Error('Could not load '+name)
    return new File([await res.blob()],name,{type:'application/pdf'})
   })))
  }catch(e){clear();fail(e)}
 }
 run.onclick=async()=>{
  clear()
  lock(true,'Processing…')
  output.textContent='Validating PDFs and extracting specification tables…'
  const body=new FormData()
  for(const file of selected)body.append('files',file)
  try{
   const res=await fetch('/demo/preview',{method:'POST',body})
   const data=await res.json()
   if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail))
   const products=data.products
   output.replaceChildren()
   const total=products.reduce((n,p)=>n+p.specs,0)
   row(output,products.length+' products',total+' specs')
   for(const tab of new Set(products.map(p=>p.tab))){
    const h=document.createElement('h3')
    h.textContent=tab
    output.append(h)
    for(const p of products.filter(p=>p.tab===tab))row(output,p.name,p.specs)
   }
   if(data.skipped.length)row(output,'Skipped — '+data.skipped.join(', '))
   url=URL.createObjectURL(new Blob([Uint8Array.from(atob(data.workbook),c=>c.charCodeAt(0))],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}))
   download.href=url
   download.hidden=false
   lock(false,data.skipped.length?data.skipped.length+' skipped':'Complete')
  }catch(e){fail(e)}
 }
 el('sample').click()
}
if(page==='architecture')chart()
else ingestion()
