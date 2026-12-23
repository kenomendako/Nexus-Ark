export const percentage=value=>Math.min(100,Math.max(0,Math.round(value*100)));
const validNumber=(value,min=0)=>Number.isInteger(value)&&value>=min&&value<=100;
export const validPosition=point=>point&&validNumber(point.x)&&validNumber(point.y);
export const validRegion=region=>validPosition(region)&&validNumber(region.width,4)&&validNumber(region.height,4)
  &&typeof region.enabled==='boolean';
export const bounded=(value,min,max)=>Math.min(max,Math.max(min,value));

export const normalizedStep=(dx,dy,{width,height})=>Math.hypot(dx/width,dy/height);
export const pace=(distance,duration)=>{
  const perSecond=distance*1000/Math.max(1,duration);
  return perSecond<.33?'slow':perSecond>=.85?'fast':'normal';
};
