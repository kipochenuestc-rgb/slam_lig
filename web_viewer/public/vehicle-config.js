const ranges = {
  wheel_radius: [0.05, 2], wheel_width: [0.05, 1], wheel_base: [0.3, 15],
  wheel_tread: [0.3, 5], front_overhang: [0, 5], rear_overhang: [0, 5],
  left_overhang: [0, 2], right_overhang: [0, 2], vehicle_height: [0.2, 6],
  max_steer_angle: [0.01, 1.4], timer_sampling_time_ms: [5, 100],
  vel_lim: [0.1, 50], vel_rate_lim: [0.1, 10], steer_lim: [0.01, 1.4],
  steer_rate_lim: [0.01, 10], acc_time_delay: [0, 5], acc_time_constant: [0.001, 5],
  steer_time_delay: [0, 5], steer_time_constant: [0.001, 5], steer_dead_band: [0, 0.5],
  x_stddev: [0, 10], y_stddev: [0, 10],
};
const vehicleKeys = ['wheel_radius', 'wheel_width', 'wheel_base', 'wheel_tread',
  'front_overhang', 'rear_overhang', 'left_overhang', 'right_overhang', 'vehicle_height', 'max_steer_angle'];
const fixed = {simulated_frame_id:'base_link', origin_frame_id:'map',
  vehicle_model_type:'DELAY_STEER_ACC_GEARED', initialize_source:'INITIAL_POSE_TOPIC',
  enable_road_slope_simulation:false, initial_engage_state:true};

export function validateVehicleConfig(input) {
  if (!input || input.schema_version !== 1 || typeof input.name !== 'string' || !input.name.trim() || input.name.length > 80)
    throw Error('车辆 JSON 需要 schema_version=1 和车辆名称 name');
  const units = {length:'m', angle:'rad', time:'s', velocity:'m/s', acceleration:'m/s^2'};
  for (const [key, value] of Object.entries(units)) if (input.units?.[key] !== value)
    throw Error('参数单位必须为米、弧度、秒和对应的速度 / 加速度单位');
  const result = {schema_version:1, name:input.name.trim(), units, vehicle:{}, simulator:{}};
  for (const [key, [min, max]] of Object.entries(ranges)) {
    const section = vehicleKeys.includes(key) ? 'vehicle' : 'simulator';
    const value = input[section]?.[key];
    if (typeof value !== 'number' || !Number.isFinite(value) || value < min || value > max)
      throw Error(`${key} 需要为 ${min} 到 ${max} 之间的数值`);
    result[section][key] = value;
  }
  if (!Number.isInteger(result.simulator.timer_sampling_time_ms)) throw Error('仿真周期必须为整数毫秒');
  for (const [key, value] of Object.entries(fixed)) {
    if (input.simulator?.[key] !== value) throw Error(`${key} 目前需要使用 ${value}`);
    result.simulator[key] = value;
  }
  if (typeof input.simulator?.add_measurement_noise !== 'boolean') throw Error('add_measurement_noise 必须为布尔值');
  result.simulator.add_measurement_noise = input.simulator.add_measurement_noise;
  if (result.simulator.steer_lim > result.vehicle.max_steer_angle) throw Error('仿真转角上限不能超过车辆最大转角');
  return result;
}

export function drawVehicle(canvas, config, angle = 0) {
  const v = config.vehicle;
  const width = canvas.clientWidth || 600;
  const height = 300;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = width * ratio;
  canvas.height = height * ratio;
  const ctx = canvas.getContext('2d');
  ctx.scale(ratio, ratio);
  ctx.clearRect(0, 0, width, height);
  const length = v.rear_overhang + v.wheel_base + v.front_overhang;
  const bodyWidth = v.wheel_tread + v.wheel_width + v.left_overhang + v.right_overhang;
  const scale = Math.min((width - 160) / length, 155 / Math.max(bodyWidth, v.wheel_tread + 2 * v.wheel_radius));
  const rear = 80 + v.rear_overhang * scale;
  const front = rear + v.wheel_base * scale;
  const y = 145;
  const left = y - (v.wheel_tread / 2 + v.wheel_width / 2 + v.left_overhang) * scale;
  ctx.fillStyle = '#eaf4ef'; ctx.strokeStyle = '#176d59'; ctx.lineWidth = 2;
  ctx.fillRect(80, left, length * scale, bodyWidth * scale);
  ctx.strokeRect(80, left, length * scale, bodyWidth * scale);
  ctx.setLineDash([5, 4]); ctx.beginPath(); ctx.moveTo(60, y); ctx.lineTo(front + v.front_overhang * scale + 20, y); ctx.stroke();ctx.setLineDash([]);
  ctx.strokeStyle = '#658277';
  for (const x of [rear, front]) {
    ctx.beginPath();ctx.moveTo(x, y-v.wheel_tread*scale/2);ctx.lineTo(x,y+v.wheel_tread*scale/2);ctx.stroke();
    for (const sign of [-1,1]) {
      ctx.save();ctx.translate(x,y+sign*v.wheel_tread*scale/2);ctx.rotate(x===front ? -angle : 0);
      ctx.fillStyle='#243c34';ctx.fillRect(-v.wheel_radius*scale,-v.wheel_width*scale/2,2*v.wheel_radius*scale,v.wheel_width*scale);ctx.restore();
    }
  }
  ctx.font='13px "Microsoft YaHei", sans-serif';ctx.fillStyle='#183b31';
  ctx.fillText('车尾',25,y+5);ctx.fillText('车头 →',Math.min(width-65,80+length*scale+8),y+5);
  ctx.fillStyle='#e67e22';ctx.beginPath();ctx.arc(rear,y,4,0,2*Math.PI);ctx.fill();
  ctx.fillStyle='#183b31';ctx.fillText('后轴中心 / base_link',rear-65,248);
  function dimension(x1,x2,y,text) {
    ctx.strokeStyle='#658277';ctx.beginPath();ctx.moveTo(x1,y);ctx.lineTo(x2,y);
    ctx.moveTo(x1,y-4);ctx.lineTo(x1,y+4);ctx.moveTo(x2,y-4);ctx.lineTo(x2,y+4);ctx.stroke();
    ctx.textAlign='center';ctx.fillText(text,(x1+x2)/2,y-8);ctx.textAlign='left';
  }
  dimension(80,80+length*scale,27,`车长 ${length.toFixed(2)} m`);
  dimension(rear,front,65,`轴距 ${v.wheel_base.toFixed(2)} m`);
  ctx.fillText(`车宽 ${bodyWidth.toFixed(2)} m · 轮距 ${v.wheel_tread.toFixed(2)} m · 车高 ${v.vehicle_height.toFixed(2)} m`,20,282);
}
