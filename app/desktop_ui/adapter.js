// Liteの既存契約と独自UIの所有者向けAPIを使う。
export class ApiError extends Error {
  constructor(status, detail, retryAfter = null) {
    super(`HTTP ${status}`);
    this.status = status;
    this.code = detail?.code;
    this.apiMessage = typeof detail?.message==='string' ? detail.message : typeof detail==='string' ? detail : null;
    this.retryAfterMs = status === 429
      ? (retryAfter && /^\d+$/.test(retryAfter) ? Math.max(1, Number(retryAfter)) * 1000 : 60000)
      : 0;
  }
}

export class DesktopApi {
  constructor(token) { this.token = token; }
  async get(path, options = {}) {
    const {timeoutMs = 10000, signal: externalSignal, responseType = 'json', ...request} = options;
    const timeoutSignal = timeoutMs > 0 ? AbortSignal.timeout(timeoutMs) : undefined;
    const signal = externalSignal && timeoutSignal && typeof AbortSignal.any === 'function'
      ? AbortSignal.any([externalSignal, timeoutSignal])
      : externalSignal || timeoutSignal;
    const headers = {Authorization: `Bearer ${this.token}`};
    if (!(request.body instanceof FormData)) headers['Content-Type'] = 'application/json';
    const response = await fetch(path, {
      ...request, headers,
      cache: 'no-store', ...(signal ? {signal} : {}),
    });
    if (responseType === 'response') return response;
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new ApiError(response.status, payload.detail, response.headers.get('Retry-After'));
    }
    return responseType === 'blob' ? response.blob() : response.json();
  }
  desktopTravel(room, action, previewId) {
    const path=this.roomPath(room,'desktop-travel');
    return action ? this.get(path,{method:'POST', body:JSON.stringify({action,preview_id:previewId??null}),timeoutMs:120000}) : this.get(path);
  }
  rooms() { return this.get('/api/v1/rooms'); }
  createRoom(profile) {
    return this.get('/api/v1/desktop/rooms', {
      method:'POST', body:JSON.stringify(profile), timeoutMs:30000,
    });
  }
  roomProfile(room, profile) {
    return this.get(`/api/v1/desktop/rooms/${encodeURIComponent(room)}`, profile
      ? {method:'PUT', body:JSON.stringify(profile), timeoutMs:20000} : {});
  }
  deleteRoom(room, payload) {
    return this.get(`/api/v1/desktop/rooms/${encodeURIComponent(room)}`, {
      method:'DELETE', body:JSON.stringify(payload), timeoutMs:30000,
    });
  }
  timers(path = '', options = {}) {
    return this.get(`/api/v1/desktop/timers${path}`, options);
  }
  async importRoom(format, files, details = null, preview = !details) {
    const body = new FormData();
    body.set('format', format);
    for (const file of files) body.append('files', file);
    if (details) for (const [key, value] of Object.entries(details)) body.set(key, value);
    const path = '/api/v1/desktop/rooms/import' + (preview ? '/preview' : '');
    const response = await fetch(path, {
      method:'POST', body, headers:{Authorization:`Bearer ${this.token}`},
      cache:'no-store', signal:AbortSignal.timeout(120000),
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new ApiError(response.status, payload.detail, response.headers.get('Retry-After'));
    }
    return response.json();
  }
  async uploadKnowledge(path, files) {
    const body = new FormData();
    for (const file of files) body.append('files', file);
    const response = await fetch(path, {
      method:'POST', body, headers:{Authorization:`Bearer ${this.token}`},
      cache:'no-store', signal:AbortSignal.timeout(90000),
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new ApiError(response.status,payload.detail,response.headers.get('Retry-After'));
    }
    return response.json();
  }
  roomPath(room, suffix) { return `/api/v1/rooms/${encodeURIComponent(room)}/${suffix}`; }
  items(room, target) {
    return this.get(this.roomPath(room, 'items?' + new URLSearchParams({target})));
  }
  managedInventory(room) { return this.get(this.roomPath(room, 'closet/inventory')); }
  manageItem(room, body) {
    return this.get(this.roomPath(room, 'closet/inventory'), {method:'POST', body:JSON.stringify(body)});
  }
  manageClosetAsset(room, body) {
    return this.get(this.roomPath(room, 'closet/assets'), {method:'POST', body:JSON.stringify(body), timeoutMs:180000});
  }
  closet(room) { return this.get(this.roomPath(room, 'closet')); }
  closetOutfit(room, body) {
    return this.get(this.roomPath(room, 'closet/outfit'), {method:'PUT', body:JSON.stringify(body)});
  }
  closetScope(room, body) {
    return this.get(this.roomPath(room, 'closet/user-scope'), {method:'PUT', body:JSON.stringify(body)});
  }
  createItem(room, payload) {
    return this.get(this.roomPath(room, 'items/generated'), {
      method: 'POST', body: JSON.stringify(payload), timeoutMs: 20000,
    });
  }
  itemAction(room, payload) {
    return this.get(this.roomPath(room, 'items/actions'), {
      method: 'POST', body: JSON.stringify(payload), timeoutMs: 20000,
    });
  }
  sceneryImageControls(room) { return this.get(this.roomPath(room,'scenery/image-controls')); }
  sceneryImageAction(room,action,body) {
    return this.get(this.roomPath(room,`scenery/image-controls/${action}`),{
      method:'POST',body:JSON.stringify(body),timeoutMs:180000,
    });
  }
  async registerSceneryImage(room,body) {
    const response=await fetch(this.roomPath(room,'scenery/image-controls/custom'),{
      method:'POST',headers:{Authorization:`Bearer ${this.token}`},body,cache:'no-store',
      redirect:'error',signal:AbortSignal.timeout(30000),
    });
    if(!response.ok)throw new ApiError(response.status,(await response.json().catch(()=>({}))).detail);
    return response.json();
  }
  scenery(room) { return this.get(this.roomPath(room, 'scenery')); }
  sceneryTimeControls(room, payload) {
    return this.get(this.roomPath(room, 'scenery/time-controls'), payload
      ? {method:'PUT', body:JSON.stringify(payload), timeoutMs:20000} : {});
  }
  regenerateScenery(room) {
    return this.get(this.roomPath(room, 'scenery/regenerate'), {method:'POST', timeoutMs:60000});
  }
  locations(room) { return this.get(this.roomPath(room, 'locations')); }
  worldSettings(room, payload) {
    return this.get(this.roomPath(room, 'world-settings'), payload
      ? {method:'PUT', body:JSON.stringify(payload), timeoutMs:20000} : {});
  }
  moveLocation(room, locationId) {
    return this.get(this.roomPath(room, 'location'), {
      method: 'POST', body: JSON.stringify({location_id: locationId}),
    });
  }
  generateTemporaryLocation(room, payload) {
    return this.get(this.roomPath(room,'temporary-location/generate'), {
      method:'POST', body:JSON.stringify(payload), timeoutMs:120000,
    });
  }
  temporaryLocation(room, payload) {
    return this.get(this.roomPath(room, 'temporary-location'), payload
      ? {method: 'PUT', body: JSON.stringify(payload)} : {});
  }
  savedTemporaryLocations(room) {
    return this.get(this.roomPath(room, 'temporary-location/saved'));
  }
  savedTemporaryLocationEntry(room, name) {
    return this.get(this.roomPath(room, 'temporary-location/saved-entry?' + new URLSearchParams({name})));
  }
  async savedTemporaryLocationImage(room, name) {
    const response = await fetch(this.roomPath(room, 'temporary-location/saved-image?' + new URLSearchParams({name})), {
      headers:{Authorization:`Bearer ${this.token}`}, cache:'no-store', redirect:'error', signal:AbortSignal.timeout(10000),
    });
    if (!response.ok) throw new ApiError(response.status, {});
    return response.blob();
  }
  saveTemporaryLocation(room, payload) {
    return this.get(this.roomPath(room, 'temporary-location/saved'), {
      method:'POST', body:JSON.stringify(payload), timeoutMs:20000,
    });
  }
  deleteTemporaryLocation(room, name) {
    return this.get(this.roomPath(room, 'temporary-location/saved?' + new URLSearchParams({name})), {
      method:'DELETE', timeoutMs:20000,
    });
  }
  providerConnections(payload) {
    return this.get('/api/v1/desktop/provider-connections', payload
      ? {method:'PUT', body:JSON.stringify(payload), redirect:'error', timeoutMs:20000} : {});
  }
  geminiKeys(payload, method='PUT') {
    return this.get('/api/v1/desktop/gemini-keys', payload
      ? {method, body:JSON.stringify(payload), redirect:'error', timeoutMs:20000} : {});
  }
  geminiKeyDeletion(name) {
    return this.get('/api/v1/desktop/gemini-keys/deletion?'+new URLSearchParams({name}));
  }
  memoryContext(room, payload) {
    return this.get(this.roomPath(room, 'memory-context'), payload
      ? {method:'PUT', body:JSON.stringify(payload), timeoutMs:20000} : {});
  }
  modelSettings(room, payload) {
    return this.get(this.roomPath(room, 'model-settings'), payload
      ? {method:'PUT',body:JSON.stringify(payload),timeoutMs:20000} : {});
  }
  refreshConversationModels(room, payload) {
    return this.get(this.roomPath(room, 'model-settings/conversation-models'), {
      method:'POST',body:JSON.stringify(payload),timeoutMs:35000,
    });
  }
  responseSettings(room, method = 'GET', payload) {
    return this.get(this.roomPath(room, 'response-settings'), {
      method, ...(payload ? {body: JSON.stringify(payload)} : {}),
    });
  }
  async history(room, options = {}) {
    const query = new URLSearchParams({limit:'50', ...options});
    try {
      return await this.get(this.roomPath(room, `chat/history/page?${query}`), {timeoutMs:30000});
    } catch(error) {
      if (error.name !== 'TimeoutError') throw error;
      throw Object.assign(new Error('History read timed out'), {code:'history_timeout'});
    }
  }
  mutateMessage(room, operation) {
    return this.get(this.roomPath(room,`chat/messages/${encodeURIComponent(operation.id)}`),{
      method:operation.kind==='edit'?'PUT':'DELETE',
      body:JSON.stringify({edit_token:operation.edit_token,action_id:operation.action_id,confirmed:true,
        ...(operation.kind==='edit'?{content:operation.content}:{})}),
    });
  }
  mutationResult(room, operation) {
    const query=new URLSearchParams({edit_token:operation.edit_token,action_id:operation.action_id});
    return this.get(this.roomPath(room,`chat/messages/${encodeURIComponent(operation.id)}/mutation?${query}`));
  }
  regenerationPreview(room, message) {
    const query=new URLSearchParams({edit_token:message.edit_token});
    return this.get(this.roomPath(room,`chat/messages/${encodeURIComponent(message.entry_id)}/regeneration/preview?${query}`),
      {timeoutMs:30000});
  }
  regenerateMessage(room, operation, {signal} = {}) {
    return this.get(this.roomPath(room,`chat/messages/${encodeURIComponent(operation.entry_id || operation.id)}/regeneration`), {
      method:'POST',timeoutMs:0,signal,
      body:JSON.stringify({edit_token:operation.edit_token, action_id:operation.action_id,
        confirmed:true, operation:operation.operation || 'generate',preview_revision:operation.preview_revision}),
    });
  }
  regenerationResult(room, operation) {
    const query=new URLSearchParams({edit_token:operation.edit_token,action_id:operation.action_id});
    return this.get(this.roomPath(room,`chat/messages/${encodeURIComponent(operation.entry_id || operation.id)}/regeneration?${query}`));
  }
  active(room) { return this.get(this.roomPath(room, 'chat/active')); }
  status(room) { return this.get(this.roomPath(room, 'status')); }
  autonomy(room) { return this.get(this.roomPath(room, 'autonomy')); }
  setAutonomyPreset(room, preset) {
    return this.get(this.roomPath(room, 'autonomy/preset'), {method:'POST', body:JSON.stringify({preset})});
  }
  saveAutonomy(room, changes) {
    return this.get(this.roomPath(room, 'autonomy/settings'), {method:'PUT', body:JSON.stringify(changes)});
  }
  itemGeneration(room, operation, payload) {
    const endpoint = {profile:'generate-profile', image:'generate-image'}[operation];
    return this.get(this.roomPath(room, 'items/' + endpoint), {
      method:'POST', body:JSON.stringify(payload), timeoutMs:120000,
    });
  }
  approveTwitterDraft(room, draft) {
    return this.get(this.roomPath(room, `twitter/drafts/${encodeURIComponent(draft.id)}/approve`), {
      method:'POST', timeoutMs:120000,
      body:JSON.stringify({content:draft.content.trim(), reply_to_url:draft.reply_to_url || null, media_paths:draft.media_paths}),
    });
  }
  stopActive(room, requestId) {
    return this.get(this.roomPath(room, 'chat/stop'), {
      method: 'POST',
      body: JSON.stringify({client_message_id: requestId}),
    });
  }
  background(room) {return this.get(this.roomPath(room,'appearance/background'));}
  backgroundSelect(room,draft) {return this.get(this.roomPath(room,'appearance/background'),{method:'PUT',body:JSON.stringify({base_revision:draft.base_revision,appearance_revision:draft.appearance_revision,source:draft.source,show:draft.show})});}
  backgroundClear(room,revision) {return this.get(this.roomPath(room,'appearance/background'),{method:'DELETE',body:JSON.stringify({base_revision:revision,confirmed:true})});}
  async backgroundUpload(room,draft) {
    const query=new URLSearchParams({source:draft.source,show:String(draft.show)});
    const response=await fetch(this.roomPath(room,'appearance/background?'+query),{method:'POST',headers:{Authorization:`Bearer ${this.token}`,'Content-Type':'application/octet-stream','If-Match':draft.base_revision,'X-Appearance-Revision':draft.appearance_revision},body:draft.file,cache:'no-store',signal:AbortSignal.timeout(60000)});
    if(!response.ok){const value=await response.json().catch(()=>({}));throw new ApiError(response.status,value.detail);}return response.json();
  }
  async backgroundImage(room,revision) {
    const response=await fetch(this.roomPath(room,'appearance/background/image?'+new URLSearchParams({revision})),{headers:{Authorization:`Bearer ${this.token}`},cache:'no-store',signal:AbortSignal.timeout(10000)});
    if(!response.ok)throw new ApiError(response.status,{});return response.blob();
  }
  editExpressionName(room, body) {
    return this.get(this.roomPath(room,'avatar/expressions/names'), {method:'POST',body:JSON.stringify(body)});
  }
  applyOlivieAvatar(room) {
    return this.get(this.roomPath(room,'avatar/apply-olivie'), {method:'POST',timeoutMs:90000});
  }
  transferAvatar(room, body) {
    return this.get(this.roomPath(room,'avatar/transfer'), {method:'POST',body:JSON.stringify(body),timeoutMs:90000});
  }
  avatarExpressions(room) { return this.get(this.roomPath(room, 'avatar/expressions')); }
  saveAvatarExpressions(room, body) {
    return this.get(this.roomPath(room, 'avatar/expressions'), {method:'PUT', body:JSON.stringify(body), timeoutMs:60000});
  }
  saveAvatarMode(room, body) {
    return this.get(this.roomPath(room, 'avatar/expressions/mode'), {method:'PUT', body:JSON.stringify(body)});
  }
  async avatarVideo(room, slot, version, signal) {
    const timeout = AbortSignal.timeout(60000);
    const response = await fetch(this.roomPath(room, `avatar/expressions/video/${encodeURIComponent(slot)}?${new URLSearchParams({version})}`), {
      headers:{Authorization:`Bearer ${this.token}`}, cache:'no-store', redirect:'error',
      signal:signal ? AbortSignal.any([signal, timeout]) : timeout,
    });
    if (!response.ok) throw new ApiError(response.status, {});
    return response.blob();
  }
  async saveAvatarVideo(room, draft) {
    const query = new URLSearchParams({format:draft.format});
    const response = await fetch(this.roomPath(room, `avatar/expressions/video/${encodeURIComponent(draft.slot)}?${query}`), {
      method:'PUT', headers:{Authorization:`Bearer ${this.token}`, 'Content-Type':'application/octet-stream',
        'If-Match':draft.version || 'missing'},
      body:draft.file, cache:'no-store', redirect:'error', signal:AbortSignal.timeout(120000),
    });
    if (!response.ok) {
      const value = await response.json().catch(()=>({}));
      throw new ApiError(response.status, value.detail);
    }
    return response.json();
  }
  async avatarExpressionImage(room, slot, version, original = false) {
    const url = this.roomPath(room, `avatar/expressions/image/${encodeURIComponent(slot)}?${new URLSearchParams({version, ...(original ? {original:true} : {})})}`);
    const response = await fetch(url, {headers:{Authorization:`Bearer ${this.token}`}, cache:'no-store',
      redirect:'error', signal:AbortSignal.timeout(10000)});
    if (!response.ok) throw new ApiError(response.status, {});
    return response.blob();
  }
  async avatarExpressionDepth(room, slot, version, {blur=-1, edge_extend=true} = {}) {
    try {
      const url = this.roomPath(room, `avatar/expressions/depth/${encodeURIComponent(slot)}?${new URLSearchParams({version, blur, edge_extend})}`);
      const response = await fetch(url, {headers:{Authorization:`Bearer ${this.token}`}, cache:'no-store',
        redirect:'error', signal:AbortSignal.timeout(60000)});
      if (response.status === 204 || !response.ok) return null;
      return {blob:await response.blob(), source:response.headers.get('X-Nexus-Depth-Source') || 'local'};
    } catch {
      return null;
    }
  }
  avatarModels() { return this.get('/api/v1/desktop/avatar-models'); }
  downloadAvatarModel(model_id) {
    return this.get('/api/v1/desktop/avatar-models/download', {
      method:'POST', body:JSON.stringify({model_id, confirmed:true}), timeoutMs:600000,
    });
  }
  changeAvatarDepth(room, slot, version, remove, model) {
    const path = this.roomPath(room, 'avatar/expressions/depth/' + encodeURIComponent(slot));
    return remove
      ? this.get(path + '/ai?' + new URLSearchParams({version}), {method:'DELETE', timeoutMs:60000})
      : this.get(path + '/generate', {method:'POST', body:JSON.stringify({version, model}), timeoutMs:150000});
  }
  async previewAvatarCutout(room, slot, version, file, engine = 'local', model) {
    const query = new URLSearchParams({slot, ...(version ? {version} : {})});
    if (engine === 'ai') {
      query.set('engine', engine);
      if (model) query.set('model', model);
    }
    const response = await fetch(this.roomPath(room, `avatar/expressions/background-preview?${query}`), {
      method:'POST', headers:{Authorization:`Bearer ${this.token}`, 'Content-Type':'application/octet-stream'},
      body:file, cache:'no-store', redirect:'error', signal:AbortSignal.timeout(engine === 'ai' ? 150000 : 120000),
    });
    if (!response.ok) {
      const value = await response.json().catch(() => ({}));
      throw new ApiError(response.status, value.detail);
    }
    return response.blob();
  }
  blinkPath(room, path, target, slot, params={}) {
    const query = new URLSearchParams({target,...params});
    // StopWatchの本体参照では取得元のslotがprofileでも待機画像を要求する。
    if (slot && (target === 'desktop' || slot === 'grip')) query.set('slot',slot);
    return this.roomPath(room, 'avatar/blink'+path+'?'+query);
  }
  avatarBlink(room, target='desktop', slot) {
    return this.get(this.blinkPath(room,'',target,slot));
  }
  detectBlinkEyes(room, source_sha256, target, slot) {
    return this.get(this.blinkPath(room,'/detect',target,slot), {
      method:'POST', body:JSON.stringify({source_sha256}), timeoutMs:30000,
    });
  }
  saveAvatarBlink(room, body, target='desktop', slot) {
    return this.get(this.blinkPath(room,'',target,slot), {method:'PUT', body:JSON.stringify(body), timeoutMs:60000});
  }
  async avatarBlinkImage(room, revision, frame = "closed", target = "desktop", slot) {
    const response = await fetch(this.blinkPath(room,'/image',target,slot,{revision,frame}),
      {headers:{Authorization:`Bearer ${this.token}`}, cache:'no-store', redirect:'error', signal:AbortSignal.timeout(15000)});
    if (!response.ok) throw new ApiError(response.status, {});
    return response.blob();
  }
  async generateAvatarBlink(room, body, target='desktop', slot) {
    const response = await fetch(this.blinkPath(room,'/preview',target,slot), {
      method:'POST', headers:{Authorization:`Bearer ${this.token}`, 'Content-Type':'application/json'},
      body:JSON.stringify(body), cache:'no-store', redirect:'error', signal:AbortSignal.timeout(135000),
    });
    if (!response.ok) {
      const value = await response.json().catch(() => ({}));
      throw new ApiError(response.status, value.detail);
    }
    return response.blob();
  }
  avatarAnimation(room) { return this.get(this.roomPath(room, 'avatar/animation')); }
  saveAvatarAnimation(room, assignment) {
    return this.get(this.roomPath(room, 'avatar/animation'), {method:'PUT', body:JSON.stringify(assignment), timeoutMs:60000});
  }
  async avatarAnimationImage(room, slot, revision) {
    const url = this.roomPath(room, `avatar/animation/image/${slot}?${new URLSearchParams({revision})}`);
    const response = await fetch(url, {headers:{Authorization:`Bearer ${this.token}`}, cache:'no-store',
      redirect:'error', signal:AbortSignal.timeout(10000)});
    if (!response.ok) throw new ApiError(response.status, {});
    return response.blob();
  }
  avatarContactOptions(room,body) {
    return this.get(this.roomPath(room,'avatar/contact-options'),body ? {method:'PUT',body:JSON.stringify(body)} : {});
  }
  avatarTouchSettings(room,image) { return this.get(this.roomPath(room,`avatar/touch-settings/${encodeURIComponent(image)}`)); }
  saveAvatarTouchSettings(room,image,body) { return this.get(this.roomPath(room,`avatar/touch-settings/${encodeURIComponent(image)}`),{method:'PUT',body:JSON.stringify(body)}); }
  appearance(room) { return this.get(this.roomPath(room,'appearance')); }
  saveAppearance(room,body) { return this.get(this.roomPath(room,'appearance'),{method:'PUT',body:JSON.stringify(body)}); }
  appearanceImages(room) { return this.get(this.roomPath(room,'appearance/images')); }
  async appearanceImage(room,kind) {
    const response=await fetch(this.roomPath(room,`appearance/images/${kind}`),{headers:{Authorization:`Bearer ${this.token}`},cache:'no-store',signal:AbortSignal.timeout(10000)});
    if(!response.ok)throw new ApiError(response.status,{});
    return response.blob();
  }
  closetImage(room,path,signal) { return this.roomImage(room, "closet/image", path, signal); }
  chatImage(room,path,signal) { return this.roomImage(room, "assets", path, signal); }
  async roomImage(room, endpoint, path, signal) {
    const response=await this.roomAssetResponse(room,endpoint,path,signal);
    const mediaType=response.headers.get('Content-Type')?.split(';',1)[0]?.toLowerCase();
    if(!['image/png','image/jpeg','image/webp','image/gif','image/apng','image/avif','image/bmp','image/tiff','image/heic','image/heif'].includes(mediaType))throw Error('Unsupported image');
    return response.blob();
  }
  async chatAttachment(room,path,signal) {
    return (await this.roomAssetResponse(room,'assets',path,signal,60000)).blob();
  }
  async roomAssetResponse(room, endpoint, path, signal, timeoutMs=10000) {
    const timeout=AbortSignal.timeout(timeoutMs);
    const query=new URLSearchParams({path});
    const response=await fetch(this.roomPath(room,`${endpoint}?${query}`),{
      headers:{Authorization:`Bearer ${this.token}`},cache:'no-store',redirect:'error',
      signal:signal ? AbortSignal.any([signal,timeout]) : timeout,
    });
    if(!response.ok)throw new ApiError(response.status,{});
    return response;
  }
  desktopTwitter(room, path, {method = 'GET', body, responseType, timeoutMs} = {}) {
    return this.get(this.roomPath(room, `desktop-twitter/${path}`), {
      method, responseType, timeoutMs,
      body: body instanceof FormData ? body : JSON.stringify(body),
    });
  }
  desktopBot(service, room, {method = 'GET', body, action} = {}) {
    const path = service === 'discord'
      ? this.roomPath(room, 'desktop-discord-bot') : '/api/v1/desktop/line-bot';
    return this.get(action ? `${path}/${action}` : path, {
      method, body:JSON.stringify(body), timeoutMs:30000,
    });
  }
  twitterDrafts(room) { return this.get(this.roomPath(room, 'twitter/drafts')); }
  letters(room, {countOnly=false}={}) { return this.get(this.roomPath(room, countOnly ? 'letters?limit=1' : 'letters')); }
  letter(room, id) {
    return this.get(this.roomPath(room, `letters/${encodeURIComponent(id)}/read`), {method:'POST'});
  }
  deleteLetter(room, id) {
    return this.get(this.roomPath(room, `letters/${encodeURIComponent(id)}?confirmed=true`), {method:'DELETE'});
  }
  note(room,kind,options={}) {
    if(['goals','questions','actions','working'].includes(kind)) return this.get(this.roomPath(room,`records/${encodeURIComponent(kind)}`))
      .then(result=>({...result,note_type:result.record_type,editable:false,headings:[]}));
    const query=new URLSearchParams({strict_read:true,...options});
    return this.get(this.roomPath(room,`notes/${encodeURIComponent(kind)}?${query}`));
  }
  saveNote(room,kind,body) { return this.get(this.roomPath(room,`notes/${encodeURIComponent(kind)}`),{method:'PUT',body:JSON.stringify(body)}); }
  saveAvatarTouch(room,event,{keepalive=false}={}) {
    return this.get(this.roomPath(room,'avatar-touch-events'),{
      method:'POST',body:JSON.stringify(event),keepalive,
    });
  }
  cheekStroke(room,event,{keepalive=false}={}) {
    return this.get(this.roomPath(room,'avatar/cheek-strokes'),{
      method:'POST',body:JSON.stringify(event),keepalive,timeoutMs:14000,
    });
  }
  cheekStrokeResult(room,eventId,{keepalive=false}={}) {
    return this.get(this.roomPath(room,`avatar/cheek-strokes/${encodeURIComponent(eventId)}`),{keepalive,timeoutMs:3000});
  }
  heartbeatFinale(room,payload) {
    return this.get(this.roomPath(room,'heartbeat/finale'),{
      method:'POST',body:JSON.stringify(payload),timeoutMs:11800,
    });
  }
  handOffer(room,payload) {
    return this.get(this.roomPath(room,'avatar/hand-offers'),{
      method:'POST',body:JSON.stringify(payload),timeoutMs:15000,
    });
  }
  handOfferResult(room,operationId) {
    return this.get(this.roomPath(room,`avatar/hand-offers/${encodeURIComponent(operationId)}`),{
      timeoutMs:5000,
    });
  }
  context(room) { return this.get(this.roomPath(room, 'chat/recovery-context')); }
  requestState(room, pending) {
    const query = new URLSearchParams({recovery_context:pending.recovery_context});
    return this.get(this.roomPath(room, `chat/requests/${encodeURIComponent(pending.id)}?${query}`), {timeoutMs:30000});
  }
  recovery(room, context) {
    return this.get(this.roomPath(room, `chat/recovery?${new URLSearchParams({recovery_context:context})}`));
  }
  recoveryAction(room, pending, kind) {
    const action=pending.actions[kind];
    return this.get(this.roomPath(room, `chat/requests/${encodeURIComponent(pending.id)}/${kind}`), {
      method:'POST', body:JSON.stringify({recovery_context:pending.recovery_context,
        expected_revision:action.revision, action_id:action.id, confirmed:true}),
    });
  }
  project(room, pending) {
    return this.get(this.roomPath(room, `chat/requests/${encodeURIComponent(pending.id)}/resume`), {
      method:'POST', body:JSON.stringify({recovery_context:pending.recovery_context,
        expected_revision:pending.projection.revision, resume_action_id:pending.projection.id}),
    });
  }
  send(room, pending) {
    return this.get(this.roomPath(room, pending.group?'chat/group':'chat'), {method: 'POST', timeoutMs: 0, body: JSON.stringify({
      group:pending.group, message: pending.message, client_message_id: pending.id, recovery_context:pending.recovery_context,
      attachments: pending.attachments || [], avatar_touches:pending.avatar_touches, stream: false, source: 'desktop_ui',
    })});
  }
  checkChatAttachments(room, attachments) {
    return this.get(this.roomPath(room,'chat/attachments/check'),{
      method:'POST',body:JSON.stringify({attachments}),
    });
  }
  uploadChatImage(room, file) { return this.uploadRoomFile(room,file,'uploads?static_image=true'); }
  uploadChatAttachment(room, file) { return this.uploadRoomFile(room,file,'uploads?chat_attachment=true'); }
  async uploadRoomFile(room, file, endpoint) {
    const body=new FormData();body.append('file',file);
    const response=await fetch(this.roomPath(room,endpoint),{method:'POST',
      headers:{Authorization:`Bearer ${this.token}`},body,cache:'no-store',signal:AbortSignal.timeout(60000)});
    if(!response.ok){const value=await response.json().catch(()=>({}));throw new ApiError(response.status,value.detail);}
    return response.json();
  }
  conversationVoice(room, payload) {
    return this.get(this.roomPath(room, 'conversation-voice'), payload
      ? {method:'PUT', body:JSON.stringify(payload), timeoutMs:20000} : {});
  }
  refreshGeminiTtsModels(room) {
    return this.get(this.roomPath(room, 'conversation-voice/gemini-tts-models'), {
      method:'POST', timeoutMs:30000,
    });
  }
  tokenUsage(room) {
    return this.get(this.roomPath(room, 'chat/token-usage'), {timeoutMs: 10000});
  }
  pastAttachments(room, limit = 40) {
    const qs = new URLSearchParams({limit: String(limit)});
    return this.get(this.roomPath(room, `chat/attachments/past?${qs}`), {timeoutMs: 20000});
  }
  activatePastAttachment(room, path) {
    return this.get(this.roomPath(room, 'chat/attachments/activate'), {
      method: 'POST', body: JSON.stringify({path}), timeoutMs: 20000,
    });
  }
  userImageGenOptions(room) {
    return this.get(this.roomPath(room, 'user-image-gen/options'), {timeoutMs: 15000});
  }
  generateUserImagePrompt(room, instruction) {
    return this.get(this.roomPath(room, 'user-image-gen/prompt'), {
      method: 'POST', body: JSON.stringify({instruction}), timeoutMs: 60000,
    });
  }
  generateUserImage(room, payload) {
    return this.get(this.roomPath(room, 'user-image-gen/generate'), {
      method: 'POST', body: JSON.stringify(payload), timeoutMs: 120000,
    });
  }
  searchChatHistory(room, query, limit = 30) {
    const qs = new URLSearchParams({q: String(query ?? ''), limit: String(limit)});
    return this.get(this.roomPath(room, `chat/history/search?${qs}`), {timeoutMs:20000});
  }
  translateThoughts(room, text) {
    return this.get(this.roomPath(room, 'chat/thoughts/translate'), {
      method:'POST', body:JSON.stringify({text}), timeoutMs:60000,
    });
  }
  synthesizeSpeech(room, {text, mode = 'trim', max_chars = 1500}) {
    return this.get(this.roomPath(room, 'tts'), {
      method:'POST', body:JSON.stringify({text, mode, max_chars}), timeoutMs:120000,
    });
  }
  async fetchAudioBlob(audioId) {
    const response = await fetch(`/api/v1/audio?${new URLSearchParams({path: audioId})}`, {
      headers:{Authorization:`Bearer ${this.token}`}, cache:'no-store', signal:AbortSignal.timeout(30000),
    });
    if (!response.ok) {
      const value = await response.json().catch(()=>({}));
      throw new ApiError(response.status, value.detail);
    }
    return response.blob();
  }
  async transcribeVoice(room, blobOrFile, filename = 'voice.webm') {
    const body = new FormData();
    body.append('file', blobOrFile, filename);
    const response = await fetch(this.roomPath(room, 'voice/transcribe'), {
      method:'POST', headers:{Authorization:`Bearer ${this.token}`},
      body, cache:'no-store', signal:AbortSignal.timeout(90000),
    });
    if (!response.ok) {
      const value = await response.json().catch(()=>({}));
      throw new ApiError(response.status, value.detail, response.headers.get('Retry-After'));
    }
    return response.json();
  }
  deleteCustomProviderConnection(profileId) {
    return this.get(`/api/v1/desktop/provider-connections/custom/${encodeURIComponent(profileId)}`, {
      method: 'DELETE', timeoutMs: 15000,
    });
  }
  vertexConnection() {
    return this.get('/api/v1/desktop/vertex-connection', {timeoutMs: 15000});
  }
  saveVertexConnection(payload) {
    return this.get('/api/v1/desktop/vertex-connection', {
      method: 'PUT', body: JSON.stringify(payload), timeoutMs: 15000,
    });
  }
  serviceKeys() {
    return this.get('/api/v1/desktop/service-keys', {timeoutMs: 15000});
  }
  saveServiceKey(payload) {
    return this.get('/api/v1/desktop/service-keys', {
      method: 'PUT', body: JSON.stringify(payload), timeoutMs: 15000,
    });
  }
  apiUsage() {
    return this.get('/api/v1/desktop/api-usage', {timeoutMs: 20000});
  }
  mediaSearchSettings() {
    return this.get('/api/v1/desktop/media-search-settings', {timeoutMs: 15000});
  }
  saveMediaSearchSettings(payload) {
    return this.get('/api/v1/desktop/media-search-settings', {
      method: 'PUT', body: JSON.stringify(payload), timeoutMs: 15000,
    });
  }
  fetchImageModels(payload) {
    return this.get('/api/v1/desktop/media-search-settings/fetch-image-models', {
      method: 'POST', body: JSON.stringify(payload), timeoutMs: 45000,
    });
  }
  modelExtras(room) {
    return this.get(this.roomPath(room, 'model-settings/extras'), {timeoutMs: 15000});
  }
  saveReasoningSettings(room, payload) {
    return this.get(this.roomPath(room, 'model-settings/reasoning'), {
      method: 'PUT', body: JSON.stringify(payload), timeoutMs: 15000,
    });
  }
  saveGenerationSettings(room, payload) {
    return this.get(this.roomPath(room, 'model-settings/generation'), {
      method: 'PUT', body: JSON.stringify(payload), timeoutMs: 15000,
    });
  }
  saveExplicitCacheSettings(room, payload) {
    return this.get(this.roomPath(room, 'model-settings/explicit-cache'), {
      method: 'PUT', body: JSON.stringify(payload), timeoutMs: 20000,
    });
  }
  desktopNotifications(room) {
    return this.get(this.roomPath(room, 'desktop-notifications'), {timeoutMs: 15000});
  }
  saveDesktopNotifications(room, payload) {
    return this.get(this.roomPath(room, 'desktop-notifications'), {
      method: 'PUT', body: JSON.stringify(payload), timeoutMs: 15000,
    });
  }
  sendRoomPushTest(room) {
    return this.get(this.roomPath(room, 'push/test'), {
      method: 'POST', body: JSON.stringify({title: 'Nexus Ark テスト通知', body: 'Web Push の接続テストです。'}), timeoutMs: 20000,
    });
  }
  weatherSettings() {
    return this.get('/api/v1/desktop/weather-settings', {timeoutMs: 15000});
  }
  saveWeatherSettings(payload) {
    return this.get('/api/v1/desktop/weather-settings', {
      method: 'PUT', body: JSON.stringify(payload), timeoutMs: 15000,
    });
  }
  searchWeatherCities(query) {
    return this.get('/api/v1/desktop/weather-settings/search', {
      method: 'POST', body: JSON.stringify({query}), timeoutMs: 20000,
    });
  }
  refreshWeather() {
    return this.get('/api/v1/desktop/weather-settings/refresh', {
      method: 'POST', timeoutMs: 20000,
    });
  }
  googleCalendarSettings(room) {
    return this.get(this.roomPath(room, 'google-calendar-settings'), {timeoutMs: 15000});
  }
  saveGoogleCalendarSettings(room, payload) {
    return this.get(this.roomPath(room, 'google-calendar-settings'), {
      method: 'PUT', body: JSON.stringify(payload), timeoutMs: 15000,
    });
  }
  googleCalendarAuthUrl(payload) {
    return this.get('/api/v1/desktop/google-calendar/auth-url', {
      method: 'POST', body: JSON.stringify(payload), timeoutMs: 15000,
    });
  }
  googleCalendarExchangeCode(payload) {
    return this.get('/api/v1/desktop/google-calendar/exchange-code', {
      method: 'POST', body: JSON.stringify(payload), timeoutMs: 30000,
    });
  }
  googleCalendarRefreshList() {
    return this.get('/api/v1/desktop/google-calendar/refresh-calendars', {
      method: 'POST', timeoutMs: 30000,
    });
  }
  googleCalendarRevoke() {
    return this.get('/api/v1/desktop/google-calendar/revoke', {
      method: 'POST', timeoutMs: 20000,
    });
  }
  systemExtras() {
    return this.get('/api/v1/desktop/system-extras', {timeoutMs: 15000});
  }
  saveSystemExtras(payload) {
    return this.get('/api/v1/desktop/system-extras', {
      method: 'PUT', body: JSON.stringify(payload), timeoutMs: 15000,
    });
  }
  repairLogs() {
    return this.get('/api/v1/desktop/system-extras/repair-logs', {
      method: 'POST', timeoutMs: 60000,
    });
  }
  chatDisplaySettings(room) {
    return this.get(this.roomPath(room, 'chat-display-settings'), {timeoutMs: 15000});
  }
  saveChatDisplaySettings(room, payload) {
    return this.get(this.roomPath(room, 'chat-display-settings'), {
      method: 'PUT', body: JSON.stringify(payload), timeoutMs: 15000,
    });
  }
}

// USERだけにIDが付く既存履歴contract。次のUSERを越えて応答を対応付けない。
export function confirmation(messages, requests, id) {
  if (requests.some(item => item.request_id === id)) return 'waiting';
  const index = messages.findIndex(item => item.role === 'user' && item.client_message_id === id);
  if (index < 0) return 'not_found';
  for (const item of messages.slice(index + 1)) {
    if (item.role === 'user') break;
    if (item.role === 'agent') return 'confirmed';
  }
  return 'incomplete';
}
