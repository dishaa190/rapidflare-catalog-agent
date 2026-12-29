const byId = id => document.getElementById(id)
const tables = ['products','specifications','active_products']
const search = byId('search')
let data, current='products', filter=null, sortKey=null, direction=1
function add(parent,tag,text){
  const item=document.createElement(tag)
  item.textContent=text
  parent.append(item)
  return item
}
function details(record){
  const list=document.querySelector('dl')
  list.replaceChildren()
  for(const [key,value] of Object.entries(record)){
    add(list,'dt',key)
    add(list,'dd',value??'NULL')
  }
  document.querySelector('dialog').showModal()
}
function select(table,product=null){
  current=table
  filter=product
  sortKey=null
  search.value=''
  render()
}
function render(){
  if(!data)return
  for(const name of tables){
    byId(name).setAttribute('aria-pressed',name===current)
    byId(name).querySelector('span').textContent=data[name].length
  }
  byId('name').textContent=current
  byId('clear').hidden=!filter
  if(filter)byId('clear').textContent=filter.name+' · ID '+filter.id+' ×'
  const specs=current==='specifications'
  const all=data[current]
  const q=search.value.trim().toLowerCase()
  const rows=all.filter(r=>(!filter||r.product_id===filter.id) &&
    Object.values(r).some(v=>String(v).toLowerCase().includes(q)))
  if(sortKey)rows.sort((a,b)=>direction*String(a[sortKey]??'').localeCompare(String(b[sortKey]??''),undefined,{numeric:true}))
  const head=document.querySelector('thead'),body=document.querySelector('tbody')
  head.replaceChildren()
  body.replaceChildren()
  const header=add(head,'tr','')
  const keys=Object.keys(all[0]||{})
  for(const key of keys){
    const button=add(add(header,'th',''),'button',key+(key===sortKey?(direction===1?' ↑':' ↓'):''))
    button.onclick=()=>{direction=sortKey===key?-direction:1;sortKey=key;render()}
  }
  for(const record of rows){
    const row=add(body,'tr','')
    row.onclick=()=>details(record)
    for(const key of keys){
      const value=record[key]
      const td=add(row,'td','')
      if(key==='name'||key==='product_id'){
        const button=add(td,'button',value+(specs?'':' →'))
        button.onclick=e=>{
          e.stopPropagation()
          if(specs)details(data.products.find(p=>p.id===value))
          else select('specifications',record)
        }
      }else{
        td.textContent=value??'NULL'
        td.title=td.textContent
        if(value===null)td.className='null'
      }
    }
  }
  byId('count').textContent=rows.length+' of '+all.length+' rows'
  byId('hint').textContent=specs?'Select a product ID to inspect its parent row':'Select a name for specifications · Click a row for details'
  byId('grid').scrollTo(0,0)
}
async function load(){
  byId('refresh').disabled=true
  try{
    const res=await fetch('/demo/database',{cache:'no-store'})
    if(!res.ok)throw Error('Database unavailable')
    data=await res.json()
    data.active_products=data.products.filter(p=>p.is_active===1)
    render()
  }catch(e){byId('count').textContent=e.message}
  finally{byId('refresh').disabled=false}
}
for(const name of tables)byId(name).onclick=()=>select(name)
byId('clear').onclick=()=>select(current)
byId('refresh').onclick=load
search.oninput=render
load()
