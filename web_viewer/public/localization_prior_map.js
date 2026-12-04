import {priorFromDrag,drawPrior} from '/localization_prior_math.js';

// 独立透明图层接管选点手势，正常模式下保持地图原有平移缩放。
export function createPriorEditor({stage,fromScreen,toScreen,height,onChange,onCancel,onWheel}) {
    const overlay=document.createElement('canvas');
    overlay.className='localization-prior';
    overlay.setAttribute('aria-label','点击选择初始点，拖拽设置朝向和搜索半径');
    stage.append(overlay);
    let editing=false, prior=null, gesture=null;
    function render() {
        const rectangle=stage.getBoundingClientRect(), dpr=window.devicePixelRatio || 1;
        overlay.width=Math.round(rectangle.width*dpr);overlay.height=Math.round(rectangle.height*dpr);
        const context=overlay.getContext('2d');context.setTransform(dpr,0,0,dpr,0,0);
        drawPrior(context,prior,toScreen);
        overlay.style.pointerEvents=editing?'auto':'none';
        overlay.style.cursor=editing?'crosshair':'';
    }
    function point(event) {
        const rectangle=stage.getBoundingClientRect();
        return [event.clientX-rectangle.left,event.clientY-rectangle.top];
    }
    overlay.addEventListener('pointerdown',event=>{
        if (!editing || event.button!==0) return;
        const pixel=point(event), world=fromScreen(...pixel);
        if (!world) return;
        event.preventDefault();overlay.setPointerCapture(event.pointerId);
        const altitude=height(...world);
        gesture={pixel,start:[...world,altitude.z],heightSource:altitude.source,previous:prior,id:event.pointerId};
        prior=priorFromDrag(gesture.start,gesture.start,prior || {},false);
        prior.height_source=gesture.heightSource;
        onChange(prior,false);render();
    });
    overlay.addEventListener('pointermove',event=>{
        if (!gesture || event.pointerId!==gesture.id) return;
        const pixel=point(event), world=fromScreen(...pixel);
        if (!world) return;
        const directed=Math.hypot(pixel[0]-gesture.pixel[0],pixel[1]-gesture.pixel[1])>=5;
        prior=priorFromDrag(gesture.start,world,gesture.previous || {},directed);
        prior.height_source=gesture.heightSource;
        onChange(prior,false);render();
    });
    overlay.addEventListener('pointerup',event=>{
        if (!gesture || event.pointerId!==gesture.id) return;
        gesture=null;onChange(prior,true);render();
    });
    overlay.addEventListener('pointercancel',()=>{
        if (!gesture) return;
        prior=gesture.previous;gesture=null;onChange(prior,true);render();
    });
    overlay.addEventListener('wheel',event=>{event.preventDefault();onWheel(event,...point(event));},{passive:false});
    window.addEventListener('keydown',event=>{
        if (editing && event.key==='Escape') {gesture=null;editing=false;render();onCancel();}
    });
    return {render,setState(state) {
        editing=Boolean(state.editing);
        if (!gesture) prior=state.prior || null;
        if (!editing) gesture=null;
        render();
    }};
}
