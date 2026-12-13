export type Context = {property:string,use:string[],property_detail:string|null,use_detail:string|null};
export type Draft = {note?:string,style?:string|null,colour?:string|null,finish?:string|null,preference?:"skip"|"defer"|"custom"};
export type Asset = {id:string,fixture:string,simulation_ref:string|null,grid:number[],raw_grid:number[],orientation:number,has_simulation:boolean};
export type Project = {id:string,title:string,rev:number,asset:Asset|null,context:Context|null,draft:Draft,shortlist:string|null};
export type Receipt = {project:Project,upload_id?:string};
export class Issue extends Error { constructor(public status:number,msg:string){super(msg)} }
export async function read(path:string,actor:string,init?:RequestInit){
 const res=await fetch('/studio-api'+path,{...init,cache:'no-store',headers:{'X-D01-Principal':actor,...init?.headers}});
 if(!res.ok){const body=await res.json().catch(()=>({}));throw new Issue(res.status,body.error || 'The local service is unavailable.')}
 return res;
}
export function writer(actor:string){
 const keys=new Map<string,string>();
 return async(path:string,body:unknown,rev?:number,method='POST',mime='application/json'):Promise<Receipt>=>{
  const mutation=method+path;
  if(!keys.has(mutation)) keys.set(mutation,crypto.randomUUID());
  const headers:Record<string,string>={'Content-Type':mime,'Idempotency-Key':keys.get(mutation)!};
  if(rev!==undefined) headers['If-Match']=String(rev);
  return (await read(path,actor,{method,headers,body:method==='DELETE'?undefined:body instanceof Blob?body:JSON.stringify(body)})).json();
 };
}
