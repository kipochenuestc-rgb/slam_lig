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
window.addEventListener('message',event=>{
  if(event.origin===location.origin&&event.source===frame?.contentWindow&&event.data?.type==='docker-terminal-status')
    status.textContent=event.data.text;
});
