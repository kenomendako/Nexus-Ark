import {avatarRegionId,avatarRegionName} from './avatar_touch_journal.js';

export const avatarTouchLimit=8;
const avatarTouchWindow=30*60*1000;

export function recentAvatarTouches(entries, now=Date.now()) {
  if(!Array.isArray(entries))return [];
  return entries.filter(entry=>entry&&(['cheek','hand'].includes(entry.part)
    ||entry.part==='custom'&&avatarRegionId(entry.region_id)&&avatarRegionName(entry.region_name))
    &&['poke','hold','stroke'].includes(entry.gesture)
    &&Number.isInteger(entry.count)&&entry.count>=1&&entry.count<=99
    &&Number.isInteger(entry.duration_ms)&&entry.duration_ms>=0&&entry.duration_ms<=120000
    &&Number.isFinite(entry.at)&&entry.at<=now&&now-entry.at<=avatarTouchWindow).slice(-avatarTouchLimit);
}
