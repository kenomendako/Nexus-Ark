import {AvatarWebGLRenderer} from './avatar_webgl.js';

export const DEFAULT_BREATHING={mode:'legacy',x:50,y:66,width:40,height:25,strength:20,parallax:45,parallax_y:25,depth:25,depth_y:15,depth_blur:-1,depth_edge_extend:true};
const NS='http://www.w3.org/2000/svg';
const reducedMotion=matchMedia('(prefers-reduced-motion: reduce)');
let filterCount=0;

function svg(tag, attributes={}) {
  const node=document.createElementNS(NS,tag);
  for(const [name,value] of Object.entries(attributes)) node.setAttribute(name,value);
  return node;
}

export class AvatarBreathing {
  constructor(image, options={}) {
    this.image=image;
    this.extras={};
    this.webgl=new AvatarWebGLRenderer(image, options);
    this.svgInitialized=false;
    reducedMotion.addEventListener('change',()=>this.sync(this.settings,this.enabled,this.extras));
    document.addEventListener('visibilitychange',()=>this.sync(this.settings,this.enabled,this.extras));
  }

  ensureSvgFilter() {
    if(this.svgInitialized) return;
    this.svgInitialized=true;
    this.id='avatar-breath-filter-'+ ++filterCount;
    const root=svg('svg',{'aria-hidden':'true',width:0,height:0});
    root.style.position='absolute';
    const defs=svg('defs');
    const filter=svg('filter',{id:this.id,x:0,y:0,width:1,height:1,primitiveUnits:'objectBoundingBox','color-interpolation-filters':'sRGB'});
    this.map=svg('feImage',{x:0,y:0,width:1,height:1,preserveAspectRatio:'none',result:'breath'});
    this.displacement=svg('feDisplacementMap',{in:'SourceGraphic',in2:'breath',xChannelSelector:'R',yChannelSelector:'G',scale:0});
    filter.append(this.map,this.displacement); defs.append(filter); root.append(defs);
    document.body.append(root);
  }

  isWebGLActive() {
    return Boolean(this.webgl?.isActive());
  }

  setBlinkProgress(progress) {
    this.webgl?.setBlinkProgress(progress);
  }

  stopSvg() {
    cancelAnimationFrame(this.animation);
    this.animation=0;
    this.image.style.removeProperty('--avatar-breath-filter');
  }

  sync(settings,enabled,extras=this.extras) {
    this.settings=settings;
    this.enabled=enabled;
    this.extras=extras || {};
    const active=Boolean(enabled) && !reducedMotion.matches && !document.hidden;

    if(this.webgl?.available) {
      this.stopSvg();
      const hasMotion = active && (this.extras.gazeEyes || settings?.mode!=='off' || (this.webgl.interactive && ((settings?.parallax ?? 45) > 0 || (settings?.parallax_y ?? 25) > 0 || (settings?.depth ?? 55) > 0 || (settings?.depth_y ?? 15) > 0)));
      this.webgl.sync(settings, hasMotion, this.extras);
      return;
    }

    if(!active || settings?.mode!=='region') {
      this.stopSvg();
      return;
    }
    this.ensureSvgFilter();
    const {x,y,width,height}=settings, key=[x,y,width,height].join(',');
    if(key!==this.mapKey) {
      this.mapKey=key;
      const canvas=document.createElement('canvas'), size=128;
      canvas.width=canvas.height=size;
      const ctx=canvas.getContext('2d'), pixels=ctx.createImageData(size,size);
      for(let row=0;row<size;row++) {
        for(let column=0;column<size;column++) {
          const u=(column/(size-1)*100-x)/(width/2), v=(row/(size-1)*100-y)/(height/2);
          const falloff=Math.max(0,1-u*u-v*v)**2;
          const i=(row*size+column)*4;
          pixels.data.set([128,128+Math.round(127*falloff),128,255],i);
        }
      }
      ctx.putImageData(pixels,0,0);
      this.map.setAttribute('href',canvas.toDataURL());
    }
    this.image.style.setProperty('--avatar-breath-filter','url(#'+this.id+')');
    if(this.animation) return;
    let last=0;
    const tick=time=>{
      if(time-last>=30) {
        last=time;
        const wave=(1-Math.cos(2*Math.PI*time/5500))/2;
        const amplitude=Math.min(12/Math.max(1,this.image.offsetHeight),.035)*this.settings.strength/100;
        this.displacement.setAttribute('scale',String(wave*amplitude));
      }
      this.animation=requestAnimationFrame(tick);
    };
    this.animation=requestAnimationFrame(tick);
  }
}
