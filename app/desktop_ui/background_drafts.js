import {randomUUID, canGenerateUUID} from './crypto_compat.js';
// FileはlocalStorageへ詰め込まず、認証文脈・タブ・ルーム別の一時draftに保持する。
let opening;
function database() {
  return opening??=(new Promise((resolve,reject)=>{
    let rejected=false;const request=indexedDB.open('nexusArk.desktop.backgroundDrafts.v1',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('drafts');
    request.onsuccess=()=>{if(rejected)request.result.close();else resolve(request.result);};request.onerror=()=>reject(request.error);request.onblocked=()=>{rejected=true;reject(Error('background draft blocked'));};
  }).catch(error=>{opening=null;throw error;}));
}
async function run(key,mode,operation) {
  if(!key)throw Error('background identity unavailable');
  const db=await database();return new Promise((resolve,reject)=>{
    const tx=db.transaction('drafts',mode),request=operation(tx.objectStore('drafts'));
    tx.oncomplete=()=>resolve(request?.result??null);tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error||Error('background draft aborted'));
  });
}
export const drafts={get:key=>run(key,'readonly',store=>store.get(key)),put:(key,value)=>run(key,'readwrite',store=>store.put(value,key)),remove:key=>run(key,'readwrite',store=>store.delete(key))};
export function tabIdentity() {
  if (!canGenerateUUID()) return null;
  const key='nexusArk.desktop.backgroundTab.v1';
  try {
    const navigation=performance.getEntriesByType('navigation')[0]?.type;
    let id=sessionStorage.getItem(key);
    if(!id||!['reload','back_forward'].includes(navigation)){id=randomUUID();sessionStorage.setItem(key,id);}
    return id;
  } catch{return randomUUID();}
}
