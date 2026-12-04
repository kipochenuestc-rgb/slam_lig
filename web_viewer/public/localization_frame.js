import * as THREE from './vendor/three.module.js';

// 车辆坐标系：X 前、Y 左、Z 上；箭杆为实体，避免细线在点云中难以辨认。
export function createVehicleFrame() {
    const frame = new THREE.Group();
    for (const [index, color] of [0xe53935, 0x159447, 0x246bfa].entries()) {
        const axis = new THREE.Group();
        const material = new THREE.MeshBasicMaterial({color, depthTest:false, depthWrite:false});
        const shaft = new THREE.Mesh(new THREE.CylinderGeometry(.018,.018,.8,8),material);
        shaft.position.y=.4;
        const head = new THREE.Mesh(new THREE.ConeGeometry(.065,.2,12),material);
        head.position.y=.9;
        axis.add(shaft,head);
        if (index===0) axis.rotation.z=-Math.PI/2;
        if (index===2) axis.rotation.x=Math.PI/2;
        frame.add(axis);

        const canvas=document.createElement('canvas');
        canvas.width=canvas.height=64;
        const ctx=canvas.getContext('2d');
        ctx.font='bold 46px sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';
        ctx.lineWidth=6;ctx.strokeStyle='#fff';ctx.strokeText('XYZ'[index],32,32);
        ctx.fillStyle='#'+new THREE.Color(color).getHexString();ctx.fillText('XYZ'[index],32,32);
        const label=new THREE.Sprite(new THREE.SpriteMaterial({map:new THREE.CanvasTexture(canvas),depthTest:false,depthWrite:false}));
        label.position.setComponent(index,1.15);label.scale.set(.3,.3,.3);
        frame.add(label);
    }
    frame.traverse(object=>{object.renderOrder=20;});
    return frame;
}

export function disposeVehicleFrame(frame) {
    const materials=new Set();
    frame.traverse(object=>{
        if (object.isMesh) object.geometry.dispose();
        if(object.material) materials.add(object.material);
    });
    for(const material of materials){material.map?.dispose();material.dispose();}
}
