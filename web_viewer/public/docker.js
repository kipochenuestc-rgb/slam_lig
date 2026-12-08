let frame;
const status = document.querySelector('#status');
function disconnect() {
  frame?.remove();frame=null;
  document.querySelector('#empty').hidden=false;
  status.textContent='终端已断开';
}
document.querySelector('#connect').onclick=()=>{
  disconnect();
  frame=document.createElement('iframe');
  frame.title='本地 Docker 交互终端';
  frame.src='/vehicle-ssh.html?mode=docker&profile='+encodeURIComponent(document.querySelector('#profile').value);
  document.querySelector('#empty').hidden=true;
  document.body.append(frame);status.textContent='正在连接 Docker…';
};
document.querySelector('#disconnect').onclick=disconnect;
async function graph(action){
  const output=document.querySelector('#graph-status');
  const buttons=[document.querySelector('#graph-open'),document.querySelector('#graph-close')];
  buttons.forEach(b=>b.disabled=true);output.textContent='正在'+(action==='start'?'打开':'关闭')+'节点关系图…';
  try{
    const profile=document.querySelector('#profile').value;
    const response=await fetch('/api/docker/graph/'+action+'?profile='+encodeURIComponent(profile),{method:'POST',signal:AbortSignal.timeout(30000)});
    const result=await response.json();if(!response.ok)throw Error(result.detail||'操作失败');
    output.textContent=result.message+(result.running?' · '+(result.profile==='mapping'?'Domain 50':'Domain 0'):'');
  }catch(error){output.textContent=error.message;}
  finally{buttons.forEach(b=>b.disabled=false);}
}
document.querySelector('#graph-open').onclick=()=>graph('start');
document.querySelector('#graph-close').onclick=()=>graph('stop');
window.addEventListener('message',event=>{
  if(event.origin===location.origin&&event.source===frame?.contentWindow&&event.data?.type==='docker-terminal-status')
    status.textContent=event.data.text;
});
