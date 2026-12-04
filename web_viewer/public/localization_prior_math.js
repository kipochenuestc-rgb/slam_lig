// 地图手势统一使用 ENU 米制坐标，航向东为 0°、北为 90°。
export function priorFromDrag(start, end, previous = {}, directed = true) {
    const dx = end[0]-start[0], dy = end[1]-start[1];
    const length = Math.hypot(dx,dy);
    return {position:[...start],
        yaw_deg:directed && length > 1e-6 ? Math.atan2(dy,dx)*180/Math.PI : previous.yaw_deg ?? 0,
        radius_m:directed && length > 1e-6 ? Math.max(.5,Math.min(50,length)) : previous.radius_m ?? 2};
}

export function drawPrior(context, prior, project) {
    if (!prior) return;
    const [e,n] = prior.position, radius = prior.radius_m;
    context.save();
    context.beginPath();
    for (let i=0;i<=64;i++) {
        const angle=i*Math.PI/32;
        const [x,y]=project(e+radius*Math.cos(angle),n+radius*Math.sin(angle));
        if (i===0) context.moveTo(x,y); else context.lineTo(x,y);
    }
    context.closePath();context.fillStyle='rgba(34,110,220,.17)';context.fill();
    context.strokeStyle='rgba(34,110,220,.7)';context.lineWidth=2;
    context.setLineDash([6,4]);context.stroke();context.setLineDash([]);
    const angle=prior.yaw_deg*Math.PI/180;
    const [x,y]=project(e,n), [tx,ty]=project(e+radius*Math.cos(angle),n+radius*Math.sin(angle));
    context.strokeStyle='rgba(24,91,194,.85)';context.lineWidth=3;
    context.beginPath();context.moveTo(x,y);context.lineTo(tx,ty);context.stroke();
    const heading=Math.atan2(ty-y,tx-x), head=11;
    context.beginPath();context.moveTo(tx,ty);
    context.lineTo(tx-head*Math.cos(heading-.45),ty-head*Math.sin(heading-.45));
    context.lineTo(tx-head*Math.cos(heading+.45),ty-head*Math.sin(heading+.45));
    context.closePath();context.fillStyle='rgba(24,91,194,.75)';context.fill();
    context.beginPath();context.arc(x,y,6,0,2*Math.PI);
    context.fillStyle='rgba(24,91,194,.55)';context.fill();
    context.strokeStyle='#fff';context.lineWidth=2;context.stroke();
    context.restore();
}
