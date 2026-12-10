const fields=[
  ['wheel_base','前后轴距','m'],['wheel_tread','轮距','m'],['wheel_radius','车轮半径','m'],
  ['wheel_width','车轮宽度','m'],['vehicle_height','车高','m'],['front_overhang','前悬','m'],
  ['rear_overhang','后悬','m'],['left_overhang','左侧余量','m'],['right_overhang','右侧余量','m'],
  ['max_steer_angle','最大前轮中心转角','rad'],['max_speed','最大速度','m/s'],['max_yaw_rate','最大角速度','rad/s']];

export function ackermannWheelAngles(v,angle){
  const curvature=Math.tan(angle)/v.wheel_base;
  return [1,-1].map(side=>Math.atan2(v.wheel_base*curvature,1-side*v.wheel_tread*curvature/2));
}

export function drawRealVehicle(canvas,v,angle){
  const width=Math.max(360,canvas.clientWidth||600),height=330,dpr=window.devicePixelRatio||1;
  canvas.width=width*dpr;canvas.height=height*dpr;
  const c=canvas.getContext('2d');c.scale(dpr,dpr);
  const length=v.front_overhang+v.wheel_base+v.rear_overhang;
  const bodyWidth=v.wheel_tread+v.wheel_width+v.left_overhang+v.right_overhang;
  const scale=Math.min((width-150)/length,160/bodyWidth),cx=width/2,cy=175;
  const rear=cx-length*scale/2+v.rear_overhang*scale,front=rear+v.wheel_base*scale;
  c.fillStyle='#fff3d6';c.strokeStyle='#d78916';c.lineWidth=2;
  c.fillRect(cx-length*scale/2,cy-bodyWidth*scale/2,length*scale,bodyWidth*scale);
  c.strokeRect(cx-length*scale/2,cy-bodyWidth*scale/2,length*scale,bodyWidth*scale);
  const wheelAngles=ackermannWheelAngles(v,angle);
  for(const x of [rear,front])for(const [index,side] of [-1,1].entries()){
    c.save();c.translate(x,cy+side*v.wheel_tread*scale/2);
    if(x===front)c.rotate(-wheelAngles[index]);
    c.fillStyle='#263238';c.fillRect(-v.wheel_radius*scale,-v.wheel_width*scale/2,2*v.wheel_radius*scale,v.wheel_width*scale);c.restore();
  }
  c.setLineDash([5,4]);c.beginPath();c.moveTo(rear,cy-90);c.lineTo(rear,cy+90);c.moveTo(front,cy-90);c.lineTo(front,cy+90);c.stroke();c.setLineDash([]);
  c.strokeStyle='#208a54';c.beginPath();c.moveTo(cx,cy);c.lineTo(cx+70*Math.cos(angle),cy-70*Math.sin(angle));c.stroke();
  c.font='14px Microsoft YaHei';c.textAlign='center';c.fillStyle='#263238';
  c.fillText(`车长 ${length.toFixed(3)} m · 车宽 ${bodyWidth.toFixed(3)} m`,cx,25);
  c.fillText(`前后轴距 ${v.wheel_base} m · 轮距 ${v.wheel_tread} m`,cx,52);
  c.fillText('← 车尾                         车头 →',cx,285);
  c.fillText(`阿克曼前轮转向 · 后轮保持直行 · 中心转角 ${(angle*180/Math.PI).toFixed(1)}°`,cx,315);
}

export async function setupRealVehicle(panel){
  const section=panel.querySelector('#real-vehicle'),output=section.querySelector('[role=status]');
  let config;
  const angle=section.querySelector('[type=range]');
  function render(data){
    config=data;angle.max=String(data.max_steer_angle*180/Math.PI);angle.min=String(-Number(angle.max));angle.value='0';
    const tbody=section.querySelector('tbody');tbody.replaceChildren();
    const dynamic=new Set(['max_steer_angle','max_speed','max_yaw_rate']);
    for(const [title,isDynamic] of [['静态参数 · 车身结构',false],['动态参数 · 运行限制',true]]){
      const heading=tbody.insertRow().insertCell();heading.colSpan=3;heading.textContent=title;
      heading.style.cssText='background:#fff3d6;font-weight:bold';
      if(!isDynamic){const model=tbody.insertRow();model.insertCell().textContent='运动学模型';model.insertCell().textContent='阿克曼 · 前轮转向';model.insertCell().textContent='—';}
      for(const [key,name,unit] of fields.filter(([key])=>dynamic.has(key)===isDynamic)){
      const row=tbody.insertRow();
      const verified=data.dimensions_verified||data.drawing_verified_fields?.includes(key);
      row.insertCell().textContent=name+(verified?'':'（待确认）');
      row.insertCell().textContent=String(data[key])+(unit==='rad'?`（${(data[key]*180/Math.PI).toFixed(1)}°）`:'');
      row.insertCell().textContent=unit;
      }
    }
    output.textContent='已加载 autoware/real/vehicle.json。'+(data.dimensions_verified?'尺寸标记为已核实。':'轴距、轮距按提供的底盘图填写，其余尺寸与转向机构仍待核实。')+' 更换配置后需重新启动地图、规划和控制；现有底盘指令转换仍待核对。';
    draw();
  }
  function draw(){if(config)drawRealVehicle(section.querySelector('canvas'),config,Number(angle.value)*Math.PI/180);}
  angle.oninput=draw;
  const observer=new ResizeObserver(draw);observer.observe(section);
  section.querySelector('[type=file]').onchange=async event=>{
    try{
      const file=event.target.files[0];if(!file)return;
      if(file.size>16000)throw Error('配置文件过大');
      const data=JSON.parse(await file.text());
      const result=await panel.request('/api/real-system/vehicle-config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
      render(result.config);
    }catch(error){output.textContent=error.message;}
    finally{event.target.value='';}
  };
  section.querySelector('#vehicle-download').onclick=()=>{
    if(!config)return;
    const url=URL.createObjectURL(new Blob([JSON.stringify(config,null,2)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='vehicle.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
  async function loadDefault(){
    const button=section.querySelector('#vehicle-load-default');button.disabled=true;
    output.textContent='正在读取默认 JSON…';
    try{
      const result=await panel.request('/api/real-system/vehicle-config');
      section.querySelector('#vehicle-default-path').textContent=result.absolute_path||result.path;
      render(result.config);
    }catch(error){output.textContent='默认 JSON 加载失败：'+error.message;}
    finally{button.disabled=false;}
  }
  section.querySelector('#vehicle-load-default').onclick=loadDefault;
  await loadDefault();
  return ()=>observer.disconnect();
}
