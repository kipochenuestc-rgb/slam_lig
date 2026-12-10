import * as THREE from './vendor/three.module.js';
import {OrbitControls} from './vendor/OrbitControls.js';
import {createLocalizationTrail} from './localization_trail.js';
const $=id=>document.getElementById(id),mode=new URLSearchParams(location.search).get('mode')||'navigation';
const editing=mode==='edit',taskMode=mode==='tasks',navigating=mode==='navigation';const selectedStations=new Set();let current=null,lanes=[],sequence=[],savedTasks=[],generation=0;
$('title').textContent=editing?'编辑导航地图':taskMode?'任务':'导航';$('title').hidden=editing||navigating;if(navigating)document.body.classList.add('navigation-mode');$('editor-fields').hidden=!editing;$('task-controls').hidden=!taskMode;$('station-batch').hidden=!editing;$('pick').closest('label').hidden=!editing;
if(editing){
  document.body.classList.add('edit-mode');
  $('edit-map-selector').append($('maps').closest('label'),$('load'));
  $('map-browser').hidden=true;
  const sidebar=document.querySelector('main>aside');
  document.body.append(sidebar);
  const footer=document.createElement('div');footer.className='station-footer';
  footer.append(sidebar.querySelector('.station-heading'),$('station-batch'));
  sidebar.append(footer);
  const sourceFooter=document.createElement('div');sourceFooter.className='map-source-footer';sourceFooter.append($('source-info'));document.querySelector('main').append(sourceFooter);
  $('view').append($('current-map'));
  $('current-map').classList.add('view-badge','current-map-badge');
  $('message').hidden=true;

}else $('source-info').hidden=true;
if(navigating){$('message').hidden=true;$('live-status').hidden=true;$('view').append($('current-map'));$('current-map').classList.add('view-badge','current-map-badge');}
let mapsReady=false;
if(taskMode){
  $('edit-map-title').textContent='选择任务地图';
  $('edit-map-selector').append($('maps').closest('label'),$('load'));
  $('map-browser').hidden=true;$('map-name').closest('label').hidden=true;$('save').hidden=true;$('save-task').disabled=true;
  $('load').textContent='载入地图';
  $('edit-map-dialog').querySelector('p').textContent='载入数据库地图后，选择站点并按顺序保存为任务。';
}
if(navigating){
  $('edit-map-title').textContent='选择导航地图';
  $('edit-map-selector').append($('maps').closest('label'),$('load'));
  $('map-browser').hidden=true;$('map-name').closest('label').hidden=true;$('save').hidden=true;$('save-task').disabled=true;
  $('edit-map-dialog').querySelector('p').textContent='从数据库中选择要导航的地图。';
}
function ensureNavigationMap(){if(navigating&&mapsReady&&!current&&!$('edit-map-dialog').open)$('edit-map-dialog').showModal();}
function ensureTaskMap(){if(taskMode&&mapsReady&&!current&&!$('edit-map-dialog').open)$('edit-map-dialog').showModal();}
window.addEventListener('message',event=>{if(event.origin===location.origin&&event.source===parent&&event.data?.type==='navigation-open')ensureNavigationMap();else if(event.origin===location.origin&&event.source===parent&&event.data?.type==='tasks-open')ensureTaskMap();});

$('edit-map').onclick=()=>{$('edit-map-error').textContent='';$('edit-map-dialog').showModal();};
$('cancel-edit').onclick=()=>$('edit-map-dialog').close();
$('pick').onchange=()=>{cancelPlacement();status($('pick').checked?'按住左键确定站点位置，拖拽指定朝向，松开完成；在“编辑地图”中保存':'已关闭添加站点');};
async function api(path,body){const r=await fetch('/api/navigation'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw Error(r.status===404?'导航地图服务未加载，请打开更新后的 Web 服务':d.detail||'请求失败');return d;}
function status(message){$('message').textContent=message;if(parent!==window)parent.postMessage({type:'navigation-status',text:message},location.origin);}
async function action(fn){try{await fn();}catch(e){status(e.message);}}
const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(50,1,.05,10000);camera.up.set(0,0,1);scene.background=new THREE.Color(0xe9ebed);
const renderer=new THREE.WebGLRenderer({antialias:true});renderer.setPixelRatio(Math.min(devicePixelRatio,2));$('view').append(renderer.domElement);
const controls=new OrbitControls(camera,renderer.domElement);let mapGroup=new THREE.Group(),stationGroup=new THREE.Group(),liveCloud;scene.add(mapGroup,stationGroup);
controls.mouseButtons={LEFT:THREE.MOUSE.ROTATE,MIDDLE:THREE.MOUSE.PAN,RIGHT:THREE.MOUSE.DOLLY};
// 网格随地图覆盖区域布置，坐标原点始终保持真实的 (0,0,0)。
let groundGrid;
let viewMode='3d',orbitOffset=null;
function setViewMode(mode){
  if(mode===viewMode)return;
  const distance=Math.max(5,camera.position.distanceTo(controls.target));
  if(mode==='2d'){
    orbitOffset=camera.position.clone().sub(controls.target);
    camera.position.copy(controls.target).add(new THREE.Vector3(0,-distance*.00001,distance));
    controls.enableRotate=false;controls.mouseButtons.LEFT=THREE.MOUSE.PAN;
  }else{
    camera.position.copy(controls.target).add((orbitOffset||new THREE.Vector3(1,-1,.8)).clone().normalize().multiplyScalar(distance));
    controls.enableRotate=true;controls.mouseButtons.LEFT=THREE.MOUSE.ROTATE;
  }
  viewMode=mode;camera.lookAt(controls.target);controls.update();
  $('view-2d').setAttribute('aria-pressed',String(mode==='2d'));$('view-3d').setAttribute('aria-pressed',String(mode==='3d'));
  document.querySelector('.mouse-badge').textContent=mode==='2d'?'左键或中键平移 · 滚轮缩放':'左键旋转 · 中键平移 · 右键或滚轮缩放';
}
$('view-2d').onclick=()=>setViewMode('2d');$('view-3d').onclick=()=>setViewMode('3d');

function axisLabel(text,color,position,size=1.5){
  const canvas=document.createElement('canvas');canvas.width=256;canvas.height=64;
  const ctx=canvas.getContext('2d');ctx.fillStyle=color;ctx.font='bold 28px sans-serif';ctx.fillText(text,8,42);
  const sprite=new THREE.Sprite(new THREE.SpriteMaterial({map:new THREE.CanvasTexture(canvas),depthTest:false}));
  sprite.position.copy(position);sprite.scale.set(size*4,size,1);return sprite;
}
// 真实地图原点，不移动至点云中心或地面，也不使用屏幕角落替代。
const originAxes=new THREE.Group();
for(const [name,color,vector] of [['X',0xd63c35,[1,0,0]],['Y',0x279647,[0,1,0]],['Z',0x2879de,[0,0,1]]]){
  const direction=new THREE.Vector3(...vector);
  const arrow=new THREE.ArrowHelper(direction,new THREE.Vector3(0,0,0),12,color,2,1);
  arrow.traverse(o=>{if(o.material){o.material.depthTest=false;o.material.depthWrite=false;}o.renderOrder=50;});
  originAxes.add(arrow,axisLabel(name,'#'+color.toString(16).padStart(6,'0'),direction.clone().multiplyScalar(14),2));
}
originAxes.add(axisLabel('O (0,0,0)','#374957',new THREE.Vector3(0,0,-3),2));
scene.add(originAxes);originAxes.visible=false;camera.position.set(20,-20,20);camera.lookAt(0,0,0);
function updateGround(){
  if(groundGrid){scene.remove(groundGrid);groundGrid.geometry.dispose();groundGrid.material.dispose();}
  const box=new THREE.Box3().setFromObject(mapGroup),center=box.getCenter(new THREE.Vector3()),extent=box.getSize(new THREE.Vector3());
  const size=Math.min(2048,Math.max(20,Math.ceil(Math.max(extent.x,extent.y)*1.2)));
  groundGrid=new THREE.GridHelper(size,size,0x9a9fa4,0xc8cdd1);groundGrid.rotation.x=Math.PI/2;
  groundGrid.position.set(Math.round(center.x),Math.round(center.y),Math.floor(box.min.z)-.05);scene.add(groundGrid);
}
const material=new THREE.PointsMaterial({color:0x39576a,size:1.6,sizeAttenuation:false});
// 使用屏幕空间三角带保证 WebGL 下真实加粗，缩放后仍保持像素宽度。
function laneStroke(line){
  const segments=[],center=line.role==='centerline';
  for(let i=1;i<line.points.length;i++)segments.push(...line.points[i-1],...line.points[i]);
  // 中心线节点顺序表示前进方向；沿弧长布置箭头，不依赖画面朝向。
  if(center){
    const lengths=line.points.slice(1).map((p,i)=>new THREE.Vector3(...p).distanceTo(new THREE.Vector3(...line.points[i])));
    const total=lengths.reduce((a,b)=>a+b,0),spacing=Math.min(8,total);
    let travelled=0,next=spacing/2;
    for(let i=0;i<lengths.length;i++){
      const length=lengths[i],start=new THREE.Vector3(...line.points[i]),end=new THREE.Vector3(...line.points[i+1]);
      const direction=end.clone().sub(start);if(length<1e-6)continue;direction.divideScalar(length);
      while(next<=travelled+length&&spacing>0){
        const tip=start.clone().addScaledVector(direction,next-travelled);
        const side=new THREE.Vector3(-direction.y,direction.x,0).normalize();
        const arrowLength=Math.min(1.2,total*.2),base=tip.clone().addScaledVector(direction,-arrowLength);
        const left=base.clone().addScaledVector(side,arrowLength*.5),right=base.clone().addScaledVector(side,-arrowLength*.5);
        segments.push(...left.toArray(),...tip.toArray(),...tip.toArray(),...right.toArray());next+=spacing;
      }
      travelled+=length;
    }
  }
  const mesh=createLocalizationTrail(segments);
  mesh.material.uniforms.width.value=center?2.5:2;
  mesh.material.uniforms.strokeColor={value:new THREE.Color(center?0x787ca8:0x00bfff)};
  mesh.material.fragmentShader='uniform vec3 strokeColor; void main(){gl_FragColor=vec4(strokeColor,1.0);}';
  mesh.renderOrder=center?12:11;return mesh;
}
function clear(group){
  for(const child of [...group.children]){
    group.remove(child);child.traverse(object=>{
      object.geometry?.dispose();
      const materials=Array.isArray(object.material)?object.material:[object.material];
      for(const material of materials){material?.map?.dispose();material?.dispose();}
    });
  }
}
function fit(){
  const box=new THREE.Box3().setFromObject(mapGroup);if(box.isEmpty())return;
  box.expandByPoint(new THREE.Vector3(0,0,0));
  const sphere=box.getBoundingSphere(new THREE.Sphere());
  const halfFov=Math.atan(Math.tan(THREE.MathUtils.degToRad(camera.fov/2))*Math.min(1,camera.aspect));
  const distance=Math.max(5,sphere.radius)*1.1/Math.sin(halfFov);
  controls.target.copy(sphere.center);camera.position.copy(sphere.center).addScaledVector((viewMode==='2d'?new THREE.Vector3(0,-.00001,1):new THREE.Vector3(1,-1,.8)).normalize(),distance);camera.lookAt(sphere.center);controls.update();
}
function redrawStations(){
  clear(stationGroup);
  for(const s of current?.stations||[]){
    const direction=new THREE.Vector3(Math.cos(s.yaw),Math.sin(s.yaw),0);
    const origin=new THREE.Vector3(s.x,s.y,s.z+.3);
    const arrow=new THREE.ArrowHelper(direction,origin,4,0xffa000,1.4,1.1);
    arrow.line.material.depthTest=false;arrow.cone.material.depthTest=false;
    arrow.line.renderOrder=30;arrow.cone.renderOrder=30;stationGroup.add(arrow);
    const shaft=new THREE.Mesh(new THREE.CylinderGeometry(.12,.12,2.6,12),new THREE.MeshBasicMaterial({color:0xffa000,depthTest:false}));
    shaft.position.copy(origin).addScaledVector(direction,1.3);
    shaft.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),direction);shaft.renderOrder=30;stationGroup.add(shaft);
    const ring=new THREE.Mesh(new THREE.RingGeometry(.6,.9,40),new THREE.MeshBasicMaterial({color:selectedStations.has(s.id)?0xf06b16:0xffa000,side:THREE.DoubleSide,depthTest:false,depthWrite:false}));
    ring.position.copy(origin);ring.renderOrder=32;stationGroup.add(ring);
    const dot=new THREE.Mesh(new THREE.CircleGeometry(.3,24),new THREE.MeshBasicMaterial({color:0xffffff,side:THREE.DoubleSide,depthTest:false,depthWrite:false}));
    dot.position.copy(origin);dot.renderOrder=33;stationGroup.add(dot);
    // 标签按实际文字宽度绘制，保持固定屏幕字号，避免空白底框遮挡车道。
    const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
    const font='600 28px "Microsoft YaHei", sans-serif';ctx.font=font;
    let text=s.name;
    while(text.length>1&&ctx.measureText(text).width>440)text=text.slice(0,-1);
    if(text!==s.name)text+='…';
    canvas.width=Math.ceil(ctx.measureText(text).width)+24;canvas.height=48;
    ctx.font=font;ctx.textBaseline='middle';ctx.lineJoin='round';ctx.strokeStyle='#ffffff';ctx.lineWidth=5;ctx.strokeText(text,12,24);ctx.fillStyle='#9b4a00';ctx.fillText(text,12,24);
    const sprite=new THREE.Sprite(new THREE.SpriteMaterial({map:new THREE.CanvasTexture(canvas),depthTest:false,depthWrite:false}));
    sprite.position.set(s.x,s.y,s.z+2);sprite.center.set(.5,0);sprite.renderOrder=40;
    sprite.userData.labelAspect=canvas.width/canvas.height;stationGroup.add(sprite);
  }
}
function updateStationLabels(){
  const height=Math.max(1,renderer.domElement.clientHeight);
  for(const sprite of stationGroup.children){
    if(!sprite.userData.labelAspect)continue;
    const depth=sprite.position.clone().applyMatrix4(camera.matrixWorldInverse);
    const worldHeight=30*2*Math.tan(THREE.MathUtils.degToRad(camera.fov/2))*Math.max(camera.near,-depth.z)/height;
    sprite.scale.set(worldHeight*sprite.userData.labelAspect,worldHeight,1);
  }
}
function changed(){status(`当前 ${current?.stations.length||0} 个站点 · 有未保存修改，请保存数据库地图`);}
function stationTable(){
  if(!editing){const table=document.createElement('table');for(const s of current?.stations||[]){const row=table.insertRow();row.insertCell().textContent=s.name;row.insertCell().textContent=(s.yaw*180/Math.PI).toFixed(1)+'°';const button=document.createElement('button');button.textContent=taskMode?'加入':'定位';button.onclick=()=>{if(taskMode){sequence.push(s.id);taskList();}else focusStation(s);};row.insertCell().append(button);}$('station-table').replaceChildren(table);return;}
  const stations=current?.stations||[];
  for(const id of selectedStations)if(!stations.some(s=>s.id===id))selectedStations.delete(id);
  const table=document.createElement('table');table.className='station-grid';
  const header=table.createTHead().insertRow(),all=document.createElement('input');all.type='checkbox';all.setAttribute('aria-label','全选站点');
  all.checked=stations.length>0&&selectedStations.size===stations.length;all.indeterminate=selectedStations.size>0&&!all.checked;
  header.insertCell().append(all);
  for(const text of ['站点名称','X / m','Y / m','Z / m','朝向 / °','操作']){const cell=document.createElement('th');cell.scope='col';cell.textContent=text;header.append(cell);}
  all.onchange=()=>{selectedStations.clear();if(all.checked)stations.forEach(s=>selectedStations.add(s.id));stationTable();redrawStations();};
  const tbody=table.createTBody();
  for(const s of stations){
    const row=tbody.insertRow();row.classList.toggle('selected',selectedStations.has(s.id));
    const check=document.createElement('input');check.type='checkbox';check.checked=selectedStations.has(s.id);check.setAttribute('aria-label','选择 '+s.name);
    check.onchange=()=>{if(check.checked)selectedStations.add(s.id);else selectedStations.delete(s.id);stationTable();redrawStations();};row.insertCell().append(check);
    for(const [key,label] of [['name','站点名称'],['x','X / m'],['y','Y / m'],['z','Z / m'],['yaw','朝向 / °']]){
      const input=document.createElement('input');input.type=key==='name'?'text':'number';input.step='0.01';input.setAttribute('aria-label',s.name+' '+label);input.className=key==='name'?'station-name':'';input.value=key==='name'?s.name:(key==='yaw'?s.yaw*180/Math.PI:s[key]).toFixed(2);
      input.onchange=()=>{const value=key==='name'?input.value:Number(input.value);if(key!=='name'&&!Number.isFinite(value))return;s[key]=key==='yaw'?value*Math.PI/180:value;redrawStations();changed();};row.insertCell().append(input);
    }
    const actions=row.insertCell();actions.className='station-actions-cell';
    const focus=document.createElement('button');focus.textContent='查看';focus.onclick=()=>focusStation(s);
    const remove=document.createElement('button');remove.textContent='删除';remove.onclick=()=>{current.stations=current.stations.filter(x=>x!==s);stationTable();redrawStations();changed();};actions.append(focus,remove);
  }
  $('station-table').replaceChildren(table);$('station-selected').textContent=`已选 ${selectedStations.size} / ${stations.length} 项`;$('delete-selected').disabled=!selectedStations.size;

}
$('delete-selected').onclick=()=>{if(!current||!selectedStations.size)return;current.stations=current.stations.filter(s=>!selectedStations.has(s.id));selectedStations.clear();stationTable();redrawStations();changed();};
function focusStation(s){controls.target.set(s.x,s.y,s.z);camera.position.set(s.x,s.y-(viewMode==='2d'?.0001:15),s.z+25);controls.update();}
function taskList(){$('task-list').replaceChildren();sequence.forEach((id,i)=>{const s=current?.stations.find(s=>s.id===id),li=document.createElement('li');li.append(document.createTextNode(`${i+1}. ${s?.name||'已删除站点'}`));for(const [label,delta] of [['↑',-1],['↓',1],['删除',0]]){const b=document.createElement('button');b.textContent=label;b.onclick=()=>{if(!delta)sequence.splice(i,1);else if(sequence[i+delta]){[sequence[i],sequence[i+delta]]=[sequence[i+delta],sequence[i]];}taskList();};li.append(b);}$('task-list').append(li);});}
async function listMaps(selected){const data=await api('/maps');$('maps').replaceChildren(new Option('选择数据库地图',''),...data.map(m=>new Option(m.name,m.id)));if(selected)$('maps').value=selected;}
async function load(id){finishStationDrag(true);cancelPlacement();const token=++generation;const data=await api('/maps/'+id);const [lines,response]=await Promise.all([api('/maps/'+id+'/lanes'),fetch('/api/navigation/maps/'+id+'/cloud')]);if(!response.ok)throw Error('点云载入失败');const buffer=await response.arrayBuffer();if(token!==generation)return;selectedStations.clear();current=data;lanes=lines;sequence=[];clear(mapGroup);const a=new Float32Array(buffer),xyz=[];for(let i=0;i<a.length;i+=4)xyz.push(a[i],a[i+1],a[i+2]);const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.Float32BufferAttribute(xyz,3));mapGroup.add(new THREE.Points(geometry,material.clone()));for(const line of lanes)mapGroup.add(laneStroke(line));originAxes.visible=true;updateGround();$('map-preview').replaceChildren(document.createTextNode(`预览 ${(a.length/4).toLocaleString()} 点`),document.createElement('br'));const hint=document.createElement('small');hint.textContent='Z 向上 · 地图坐标 / m';$('map-preview').append(hint);$('current-map').textContent='当前地图：'+data.name;$('save-map').disabled=false;$('save-as').disabled=false;$('map-name').value=data.name;$('folder-path').value=data.folder_path||'';$('source-info').textContent=`来源：${data.folder_path||data.hdmap_path}${data.draft?' · 未保存草稿':''}`;$('pick').disabled=false;$('pick').checked=false;stationTable();redrawStations();taskList();if(taskMode)$('save-task').disabled=false;fit();status(`已加载 ${data.name}，${data.stations.length} 个站点`);}
// 添加站点采用与 Goal Pose 一致的按下—拖向—松开交互。
let placement=null;
function planeHit(event,z){
  const rect=renderer.domElement.getBoundingClientRect(),ray=new THREE.Raycaster();
  ray.setFromCamera(new THREE.Vector2((event.clientX-rect.left)/rect.width*2-1,-(event.clientY-rect.top)/rect.height*2+1),camera);
  return ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,0,1),-z),new THREE.Vector3());
}
function cancelPlacement(){
  if(!placement)return;
  const {preview,pointerId}=placement;placement=null;scene.remove(preview);
  preview.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});
  if(renderer.domElement.hasPointerCapture(pointerId))renderer.domElement.releasePointerCapture(pointerId);
  controls.enabled=true;
}
// Drag on a horizontal plane at the original station elevation; never alter Z or yaw.
let stationDrag=null;
function stationAtPointer(event){
  const rect=renderer.domElement.getBoundingClientRect();let best=null,bestDistance=22;
  camera.updateMatrixWorld();
  for(const station of current?.stations||[]){
    const point=new THREE.Vector3(station.x,station.y,station.z+.3).project(camera);
    if(point.z < -1||point.z>1)continue;
    const distance=Math.hypot(rect.left+(point.x+1)*rect.width/2-event.clientX,rect.top+(1-point.y)*rect.height/2-event.clientY);
    if(distance<bestDistance){best=station;bestDistance=distance;}
  }
  return best;
}
function finishStationDrag(cancel=false){
  if(!stationDrag)return;
  const drag=stationDrag;stationDrag=null;
  if(cancel){drag.station.x=drag.x;drag.station.y=drag.y;}
  if(renderer.domElement.hasPointerCapture(drag.pointerId))renderer.domElement.releasePointerCapture(drag.pointerId);
  controls.enabled=true;renderer.domElement.style.cursor='';
  stationTable();redrawStations();
  if(drag.moved&&!cancel)changed();
}
renderer.domElement.addEventListener('pointerdown',event=>{
  if(!editing||event.button!==0||!current)return;
  const station=stationAtPointer(event);if(!station)return;
  const hit=planeHit(event,station.z);if(!hit)return;
  event.stopImmediatePropagation();event.preventDefault();cancelPlacement();
  selectedStations.clear();selectedStations.add(station.id);stationTable();redrawStations();
  stationDrag={station,pointerId:event.pointerId,x:station.x,y:station.y,start:hit,moved:false,screenX:event.clientX,screenY:event.clientY};
  controls.enabled=false;renderer.domElement.style.cursor='grabbing';renderer.domElement.setPointerCapture(event.pointerId);
},true);
renderer.domElement.addEventListener('pointermove',event=>{
  if(!stationDrag){if(editing)renderer.domElement.style.cursor=stationAtPointer(event)?'grab':'';return;}
  if(event.pointerId!==stationDrag.pointerId)return;
  event.stopImmediatePropagation();event.preventDefault();
  if(Math.hypot(event.clientX-stationDrag.screenX,event.clientY-stationDrag.screenY)<4&&!stationDrag.moved)return;
  const hit=planeHit(event,stationDrag.station.z);if(!hit)return;
  stationDrag.moved=true;
  stationDrag.station.x=+(stationDrag.x+hit.x-stationDrag.start.x).toFixed(3);
  stationDrag.station.y=+(stationDrag.y+hit.y-stationDrag.start.y).toFixed(3);
  redrawStations();stationTable();
},true);
renderer.domElement.addEventListener('pointerup',event=>{
  if(!stationDrag||event.pointerId!==stationDrag.pointerId)return;
  event.stopImmediatePropagation();finishStationDrag();
},true);
renderer.domElement.addEventListener('pointercancel',()=>finishStationDrag(true));
renderer.domElement.addEventListener('lostpointercapture',()=>finishStationDrag(true));
window.addEventListener('keydown',event=>{if(event.key==='Escape')finishStationDrag(true);});
window.addEventListener('blur',()=>finishStationDrag(true));
renderer.domElement.addEventListener('pointerdown',event=>{
  if(!editing||!$('pick').checked||!current||event.button!==0)return;
  event.stopImmediatePropagation();event.preventDefault();cancelPlacement();
  const points=lanes.flatMap(l=>l.points),rough=planeHit(event,controls.target.z);if(!points.length||!rough)return;
  const near=points.reduce((a,b)=>Math.hypot(b[0]-rough.x,b[1]-rough.y)<Math.hypot(a[0]-rough.x,a[1]-rough.y)?b:a);
  const start=planeHit(event,near[2]);if(!start)return;
  const preview=new THREE.ArrowHelper(new THREE.Vector3(1,0,0),start.clone().add(new THREE.Vector3(0,0,.3)),2,0xff9900,.7,.5);
  preview.line.material.depthTest=false;preview.cone.material.depthTest=false;preview.renderOrder=30;scene.add(preview);
  placement={start,preview,pointerId:event.pointerId,x:event.clientX,y:event.clientY,yaw:0,valid:false};
  controls.enabled=false;renderer.domElement.setPointerCapture(event.pointerId);
  status('拖拽箭头指定站点朝向，松开确认；Esc 取消');
},true);
function updatePlacement(event){
  if(!placement||event.pointerId!==placement.pointerId)return;
  const hit=planeHit(event,placement.start.z);if(!hit)return;
  const delta=hit.sub(placement.start);delta.z=0;
  placement.valid=Math.hypot(event.clientX-placement.x,event.clientY-placement.y)>=8&&delta.length()>.05;
  if(!placement.valid)return;
  placement.yaw=Math.atan2(delta.y,delta.x);placement.preview.setDirection(delta.clone().normalize());
  placement.preview.setLength(Math.max(1,delta.length()),.7,.5);
}
renderer.domElement.addEventListener('pointermove',event=>{if(!placement)return;event.stopImmediatePropagation();updatePlacement(event);},true);
renderer.domElement.addEventListener('pointerup',event=>{
  if(!placement||event.pointerId!==placement.pointerId)return;event.stopImmediatePropagation();updatePlacement(event);
  const p=placement;
  if(p.valid){current.stations.push({id:crypto.randomUUID(),name:`站点 ${current.stations.length+1}`,x:+p.start.x.toFixed(3),y:+p.start.y.toFixed(3),z:p.start.z,yaw:p.yaw});stationTable();redrawStations();changed();}
  else status('尚未添加站点：请按住左键并拖拽方向后松开');
  cancelPlacement();
},true);
renderer.domElement.addEventListener('pointercancel',cancelPlacement);
renderer.domElement.addEventListener('lostpointercapture',cancelPlacement);
window.addEventListener('keydown',event=>{if(event.key==='Escape')cancelPlacement();});
window.addEventListener('blur',cancelPlacement);
$('load').onclick=()=>action(async()=>{if(!$('maps').value)throw Error('请选择数据库地图');await load($('maps').value);if(editing||navigating||taskMode)$('edit-map-dialog').close();});$('fit').onclick=fit;
$('browse-folder').onclick=()=>action(async()=>{const picker=window.parent.pywebview?.api;if(!picker?.choose_directory)throw Error('请在左侧输入 Autoware 地图文件夹完整路径');const folder=await picker.choose_directory('maps');if(folder)$('folder-path').value=folder;});
$('new').onclick=()=>{$('create-map-error').textContent='';$('new-map-name').value='';$('folder-path').value='';$('create-map-dialog').showModal();};
$('cancel-create').onclick=()=>$('create-map-dialog').close();
$('confirm-create').onclick=async()=>{
  const button=$('confirm-create');button.disabled=true;$('create-map-error').textContent='正在检查并加载地图…';
  try{
    const draft=await api('/import-folder',{folder_path:$('folder-path').value.trim()});
    const saved=await api('/maps',{...draft,name:$('new-map-name').value.trim()||draft.name});
    await listMaps(saved.id);await load(saved.id);
    $('pick').checked=true;$('create-map-dialog').close();
    status('数据库地图已创建，请按住左键拖拽添加带方向的站点，再保存修改');
  }catch(error){$('create-map-error').textContent=error.message;}
  finally{button.disabled=false;}
};
async function saveMap(){try{if(!current?.id||current.id.startsWith('draft-'))throw Error('请先选择数据库地图或创建地图');current=await api('/maps',{...current,name:$('map-name').value,pointcloud_path:current?.pointcloud_path,hdmap_path:current?.hdmap_path,stations:current?.stations||[]});await listMaps(current.id);await load(current.id);status('数据库地图已保存');$('edit-map-error').textContent='';$('edit-map-dialog').close();}catch(error){$('edit-map-error').textContent=error.message;status(error.message);}}
$('save').onclick=saveMap;$('save-map').onclick=saveMap;
$('save-task').onclick=()=>action(async()=>{if(!current?.id)throw Error('请先选择地图');const d=await api('/tasks',{name:$('task-name').value,map_id:current.id,station_ids:sequence});await refreshTasks();$('tasks').value=d.id;status('任务已保存');});
async function refreshTasks(){savedTasks=await api('/tasks');$('tasks').replaceChildren(new Option('选择任务',''),...savedTasks.map(t=>new Option(t.name,t.id)));}
$('load-task').onclick=()=>action(async()=>{const t=savedTasks.find(t=>t.id===$('tasks').value);if(!t)throw Error('请选择任务');await load(t.map_id);sequence=t.station_ids;taskList();$('task-name').value=t.name;});
$('run').onclick=()=>action(async()=>{const id=$('tasks').value,t=savedTasks.find(t=>t.id===id);if(!t||t.map_id!==current?.id||JSON.stringify(sequence)!==JSON.stringify(t.station_ids))throw Error('请先保存或载入当前任务');await api('/tasks/'+id+'/run',{});status('任务已提交，查看下方执行进度');});
$('stop').onclick=()=>action(async()=>{const d=await api('/mission/stop',{});status(d.message);});
async function poll(){try{const d=await api('/live');const matching=current?.hdmap_path.replaceAll(String.fromCharCode(92),'/').endsWith(d.map_file||'__unknown__');if(!matching){d.stale=true;d.points=[];}$('live-status').textContent=d.stale?'实时扫描未接入或已过期':'实时扫描正常';if(liveCloud){scene.remove(liveCloud);liveCloud.geometry.dispose();liveCloud.material.dispose();liveCloud=null;}if(!d.stale&&d.points?.length){const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(d.points.flat(),3));liveCloud=new THREE.Points(g,new THREE.PointsMaterial({color:0xff8d33,size:3,sizeAttenuation:false}));scene.add(liveCloud);}if(taskMode){const m=await api('/mission');$('mission').textContent=`${m.message} ${m.total?` · ${m.index+1}/${m.total}`:''}${m.distance_m!==undefined?` · 剩余 ${m.distance_m} m`:''}`;}}catch(e){$('live-status').textContent='实时状态不可用：'+e.message;}setTimeout(poll,1000);}
new ResizeObserver(()=>{const r=$('view').getBoundingClientRect();renderer.setSize(r.width,r.height);camera.aspect=r.width/r.height;camera.updateProjectionMatrix();}).observe($('view'));
renderer.setAnimationLoop(()=>{controls.update();camera.updateMatrixWorld();
const originDepth=new THREE.Vector3().applyMatrix4(camera.matrixWorldInverse);
const originMetresPerPixel=2*Math.tan(THREE.MathUtils.degToRad(camera.fov/2))*Math.max(camera.near,-originDepth.z)/Math.max(1,renderer.domElement.clientHeight);
originAxes.scale.setScalar(Math.max(.1,originMetresPerPixel*60/12));
updateStationLabels();for(const object of mapGroup.children)if(object.material?.uniforms?.viewport)object.material.uniforms.viewport.value.set(Math.max(1,renderer.domElement.clientWidth),Math.max(1,renderer.domElement.clientHeight));renderer.render(scene,camera);});
await action(async()=>{await listMaps();mapsReady=true;if(taskMode)await refreshTasks();});ensureNavigationMap();ensureTaskMap();poll();

$('save-as').onclick=()=>{if(!current)return;$('save-as-name').value=current.name+' 副本';$('save-as-error').textContent='';$('save-as-dialog').showModal();};
$('cancel-save-as').onclick=()=>$('save-as-dialog').close();
$('confirm-save-as').onclick=async()=>{
  const button=$('confirm-save-as');button.disabled=true;
  try{
    const name=$('save-as-name').value.trim();if(!name)throw Error('请输入新地图名称');
    const copy={...current,name,stations:current.stations.map(s=>({...s,id:crypto.randomUUID()}))};delete copy.id;
    const saved=await api('/maps',copy);await listMaps(saved.id);await load(saved.id);
    $('save-as-dialog').close();status('已另存为：'+saved.name);
  }catch(error){$('save-as-error').textContent=error.message;}finally{button.disabled=false;}
};
