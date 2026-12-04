import * as THREE from './vendor/three.module.js';

// 普通 WebGL 线宽常被限制为 1 px；使用屏幕空间带状网格保持 4 px。
export function createLocalizationTrail(segments) {
    const starts=[],ends=[],sides=[],along=[];
    for(let i=0;i<segments.length;i+=6) {
        const a=segments.slice(i,i+3),b=segments.slice(i+3,i+6);
        if(![...a,...b].every(Number.isFinite) || Math.hypot(...a.map((v,j)=>v-b[j]))<1e-8) continue;
        for(const [t,side] of [[0,-1],[1,-1],[1,1],[0,-1],[1,1],[0,1]]) {
            starts.push(...a);ends.push(...b);sides.push(side);along.push(t);
        }
    }
    const geometry=new THREE.BufferGeometry();
    geometry.setAttribute('position',new THREE.Float32BufferAttribute(starts,3));
    geometry.setAttribute('end',new THREE.Float32BufferAttribute(ends,3));
    geometry.setAttribute('side',new THREE.Float32BufferAttribute(sides,1));
    geometry.setAttribute('along',new THREE.Float32BufferAttribute(along,1));
    const material=new THREE.ShaderMaterial({
        uniforms:{viewport:{value:new THREE.Vector2(1,1)},width:{value:4}},
        depthTest:false,depthWrite:false,side:THREE.DoubleSide,
        vertexShader:`
            attribute vec3 end;
            attribute float side;
            attribute float along;
            uniform vec2 viewport;
            uniform float width;
            void main() {
                vec4 a=projectionMatrix*modelViewMatrix*vec4(position,1.0);
                vec4 b=projectionMatrix*modelViewMatrix*vec4(end,1.0);
                if(a.w<=0.0 || b.w<=0.0) {gl_Position=vec4(2.0,2.0,2.0,1.0);return;}
                vec2 delta=(b.xy/b.w-a.xy/a.w)*viewport;
                vec2 normal=vec2(-delta.y,delta.x)/max(length(delta),0.0001);
                vec4 p=mix(a,b,along);
                p.xy+=normal*side*width/viewport*p.w;
                gl_Position=p;
            }`,
        fragmentShader:`void main(){gl_FragColor=vec4(0.035,0.36,0.76,1.0);}`
    });
    const trail=new THREE.Mesh(geometry,material);
    trail.frustumCulled=false;trail.renderOrder=10;
    return trail;
}
