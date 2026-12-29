const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
let project = null, projects = [], settings = {}, clipLength = 30, busy = false, activeClipEnd = null;
let toastTimer, currentJob = null;
const esc = text => String(text ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const time = seconds => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;

async function api(path, body, options = {}) {
  const response = await fetch(path, body === undefined ? options : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body), ...options});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Request failed. Please try again.');
  return result;
}
function toast(message, error = false) {
  $('#toast').textContent = message; $('#toast').className = error ? 'error' : ''; $('#toast').hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $('#toast').hidden = true, error ? 10000 : 5000);
}
function setBusy(value) {
  busy = value;
  for (const selector of ['#demoButton', '#linkButton', '#videoFile', '#analyzeButton', '#importButton', '#importStart', '#importMinutes', '#newProjectButton', '#studioNav', '#projectsNav', '#gameProfile']) $(selector).disabled = value;
  $$('.recent-project,.project-item,.clip-info button').forEach(b => b.disabled = value);
  $('#analyzeButton').disabled = value || !(project?.media || project?.youtube_id) || !settings.ffmpeg;
  const restoreAudio = project?.source_kind === 'youtube' && project.media && !project.media.has_audio;
  if (value && project?.youtube_id && (!project.media || restoreAudio)) {
    $('#importNoticeHeading').textContent = restoreAudio ? 'Restoring the original audio…' : 'Importing video and original audio…';
    $('#importNoticeText').textContent = 'Processing is running. Your clips will appear automatically when it finishes. No separate video upload is needed.';
    $('#importButton').textContent = 'Processing…';
    $('#sourceLabel').textContent = 'Import in progress · video and original audio';
  }
  $('#analyzeButton').innerHTML = restoreAudio ? '♫ &nbsp; Restore original audio <span>→</span>' : project?.youtube_id && !project.media ? '↥ &nbsp; Import & find highlights <span>→</span>' : '✦ &nbsp; Find highlights <span>→</span>';
  $('#dropzone').style.pointerEvents = value ? 'none' : '';
  $('#dropzone').setAttribute('aria-disabled', String(value));
}
async function job(start) {
  setBusy(true); $('#progressPanel').hidden = false;
  $('#jobProgress').value = 0; $('#progressPercent').textContent = '0%';
  $('#progressMessage').textContent = 'Starting…';
  try {
    const {job_id} = await start(); currentJob = job_id; $('#cancelJob').hidden = false;
    const deadline = Date.now() + 20 * 60 * 1000;
    while (Date.now() < deadline) {
      const status = await api(`/api/jobs/${job_id}`);
      $('#progressMessage').textContent = status.message;
      const progress = Math.max(Number($('#jobProgress').value), status.progress);
      $('#jobProgress').value = progress;
      $('#progressPercent').textContent = `${progress}%`;
      if (['error', 'interrupted', 'cancelled'].includes(status.state)) throw new Error(status.message);
      if (status.state === 'done') return status.result?.id ? await api(`/api/projects/${status.result.id}`) : status.result;
      await new Promise(resolve => setTimeout(resolve, 1000));
    }
    throw new Error('Processing is taking longer than expected. Reopen the project to check saved results.');
  } finally { currentJob = null; $('#cancelJob').hidden = true; setBusy(false); $('#progressPanel').hidden = true; }
}
async function refreshProjects() {
  projects = await api('/api/projects');
  $('#projectCount').textContent = projects.length;
  $('#recentProjects').innerHTML = projects.length ? projects.slice(0, 6).map(p => `<button class="recent-project" data-project="${p.id}">${esc(p.title)}</button>`).join('') : '<p class="muted tiny">Your next great clip starts here.</p>';
  $('#projectList').innerHTML = projects.length ? projects.map(p => `<button class="panel project-item" data-project="${p.id}"><span class="tag">${p.demo ? 'PRACTICE' : p.media ? 'VIDEO READY' : 'LINKED'}</span><h2>${esc(p.title)}</h2><p>${new Date(p.created * 1000).toLocaleDateString()} · ${p.media ? time(p.media.duration) : 'Awaiting upload'}</p><small>${p.clips.length} suggestions &nbsp; Open project →</small></button>`).join('') : '<p class="muted">No projects yet. Import your first recording in Clip studio.</p>';
  $$('[data-project]').forEach(button => button.onclick = () => openProject(button.dataset.project).catch(error => toast(error.message, true)));
  setBusy(busy);
}
function showView(which) {
  $('#createView').hidden = which !== 'studio'; $('#projectsView').hidden = which !== 'projects';
  $('#studioNav').classList.toggle('active', which === 'studio'); $('#projectsNav').classList.toggle('active', which === 'projects');
  $('.breadcrumbs strong').textContent = which === 'studio' ? 'Clip studio' : 'My projects';
}
async function openProject(id) {
  if (busy) return;
  project = await api(`/api/projects/${id}`); showView('studio'); renderProject();
  $('#editorSection').scrollIntoView({behavior:'smooth', block:'start'});
  if (project.active_job) {
    const pid = project.id, jid = project.active_job;
    try { await job(() => Promise.resolve({job_id:jid})); project = await api(`/api/projects/${pid}`); renderProject(); await refreshProjects(); }
    catch (error) { await showProjectError(error); }
  }
}
function renderProject() {
  $('#editorSection').hidden = !project; $('#featureStrip').hidden = !!project;
  if (!project) return;
  sessionStorage.setItem('clipforge-project', project.id);
  $('#projectTitle').textContent = project.title;
  $('#gameProfile').value = project.requested_profile || 'auto';
  const restoreAudio = project.source_kind === 'youtube' && project.media && !project.media.has_audio;
  $('#projectMeta').textContent = project.media ? `${time(project.media.duration)} · ${project.media.width} × ${project.media.height} · ${project.media.has_audio ? 'Video + original audio' : 'Video only'}${project.source_kind === 'youtube' ? ` · Source section ${time(project.import_start)}–${time(project.import_start + project.media.duration)}` : ''}` : 'YouTube linked · video and original audio will be imported automatically';
  $('#importNotice').hidden = !project.youtube_id || (!!project.media && !restoreAudio);
  $('#importNoticeHeading').textContent = restoreAudio ? 'This earlier import needs its original audio.' : 'Ready to turn this link into clips?';
  $('#importNoticeText').textContent = project.import_error || (restoreAudio ? 'Restore audio automatically from the same YouTube link. No separate upload is needed.' : 'Import the selected section with its original audio, then find highlights automatically.');
  $('#importNotice').classList.toggle('failed', !!project.import_error);
  $('#importButton').textContent = restoreAudio ? 'Restore original audio →' : project.import_error ? 'Retry import →' : 'Import & find highlights →';
  $('#demoBadge').hidden = !project.demo;
  $('#durationLabel').textContent = project.media ? time(project.media.duration) : '';
  $('#sourceLabel').textContent = project.demo ? 'Synthetic test footage · no audio' : project.source_kind === 'youtube' ? `Imported YouTube section · ${project.media?.has_audio ? 'Original audio' : 'Audio restoration available'}` : project.media ? 'Original recording' : 'YouTube preview · import still needed';
  activeClipEnd = null;
  if (project.media) {
    $('#mediaContainer').innerHTML = `<video id="sourceVideo" controls playsinline preload="metadata" src="/media/${project.id}/${project.source_file || 'source.mp4'}?v=${encodeURIComponent(project.media_revision || project.created)}"></video>`;
    $('#sourceVideo').ontimeupdate = event => { if (activeClipEnd !== null && event.target.currentTime >= activeClipEnd) { event.target.pause(); activeClipEnd = null; } };
  } else if (project.youtube_id) {
    $('#mediaContainer').innerHTML = `<iframe title="YouTube source preview" src="https://www.youtube-nocookie.com/embed/${project.youtube_id}?rel=0" allow="encrypted-media; picture-in-picture; fullscreen" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>`;
  }
  $('#resultsSection').hidden = !(project.clips?.length || project.analysis_version);
  if (project.clips?.length || project.analysis_version) renderClips();
  renderHistory();
  setBusy(busy);
}
function renderClips() {
  $('#resultCount').textContent = `${project.clips.length}`;
  $('#analysisLabel').textContent = project.analysis_profile === 'wukong' ? 'Black Myth: Wukong HUD profile: enemy/impact evidence followed by stable reward and settling cues. Review inferred outcomes. Saved edits keep their earlier boundaries.' : project.mode === 'ai' ? 'Sampled-frame AI review. Watch each clip before exporting.' : 'Activity sequences with lead-in and a quieter ending. Review buildup and payoff. Saved edits keep their earlier boundaries.';
  $('#noMoments').hidden = project.generated_clip_count === undefined ? !!project.clips.length : project.generated_clip_count > 0;
  $('#noMoments').textContent = project.analysis_profile === 'wukong' ? (project.combat_diagnostics?.status === 'unsupported_hud_layout' ? 'The Wukong profile needs standard 16:9 gameplay. Choose General activity for other layouts.' : 'No complete Wukong encounters met the HUD, reward and settling checks. Try another section or a longer target. The profile supports the standard HUD layout.') : 'No distinct activity sequences were found. Try a different section or review your recording.';
  const activity = project.activity || [];
  const binCount = Math.min(150, activity.length);
  const bins = Array.from({length: binCount}, (_, i) => {
    const start = Math.floor(i * activity.length / binCount), end = Math.max(start + 1, Math.floor((i + 1) * activity.length / binCount));
    return Math.max(...activity.slice(start, end));
  });
  $('#activityChart').innerHTML = bins.map(v => `<i class="${v > .7 ? 'hot' : ''}" style="height:${Math.max(5, v * 100)}%"></i>`).join('');
  $('#clipCards').innerHTML = project.clips.map((c, i) => `<article class="clip-card" data-clip="${c.id}"><button class="clip-thumb" aria-label="Preview ${esc(c.title)}"><img src="/media/${project.id}/${c.id}.jpg" alt="Candidate frame"><span class="play">▷</span><span class="clip-number">${c.saved ? 'SAVED EDIT' : 'SUGGESTION'} ${String(i + 1).padStart(2, '0')}</span><span class="clip-duration">${time(c.end - c.start)}</span></button><div class="clip-info"><h3>${esc(c.title)}</h3><span class="score-pill">${esc(c.label)}${["Context score", "Activity score", "Combat evidence"].includes(c.label) ? ` &middot; ${esc(c.moment_score ?? c.activity)}/100` : ""}</span><p>${esc(c.reason)}</p>${c.needs_review ? '<span class="boundary-warning">Review boundaries</span>' : ''}<div class="trim-row"><label>Start (seconds)<input class="trim-start" type="number" min="0" max="${c.source_duration || project.media.duration}" step="0.1" value="${c.start}"></label><label>End (seconds)<input class="trim-end" type="number" min="1" max="${c.source_duration || project.media.duration}" step="0.1" value="${c.end}"></label></div><label>Export canvas<select class="export-format" aria-label="Export canvas" aria-describedby="canvas-note-${c.id}">${(settings.export_canvases || [{value:"landscape",label:"16:9 Landscape"},{value:"vertical_crop",label:"9:16 Fill phone screen (crop)"},{value:"vertical",label:"9:16 Full frame (padding)"},{value:"square",label:"1:1 Square"}]).map(f => `<option value="${esc(f.value)}">${esc(f.label)}</option>`).join('')}</select><small class="canvas-hint" id="canvas-note-${c.id}">Phone fill crops the sides around the center. Padded vertical keeps the whole game frame.</small></label><button class="secondary save-button">Save edits</button><span class="save-status" role="status">${c.revision ? `Saved revision ${c.revision}` : "Unsaved suggestion"}</span><button class="primary export-button">↧ &nbsp; Export MP4</button><a class="download-link" hidden>Download clip ↗</a></div></article>`).join('');
  $$('.clip-card').forEach(card => {
    const clip = project.clips.find(c => c.id === card.dataset.clip);
    $('.export-format', card).value = clip.format || 'landscape';
    const getTrim = () => {
      const start = Number($('.trim-start', card).value), end = Number($('.trim-end', card).value);
      if (![start, end].every(Number.isFinite) || start < 0 || end > (clip.source_duration || project.media.duration) || end - start < 1 || end - start > 180) throw new Error('Choose 1–180 seconds inside your recording.');
      return {start, end};
    };
    $('.clip-thumb', card).onclick = () => {
      try { const {start, end} = getTrim(); const video = $('#sourceVideo'); const url = `/media/${project.id}/${clip.source_file || project.source_file || 'source.mp4'}`; if (new URL(video.src).pathname !== url) video.src = url; video.currentTime = start; activeClipEnd = end; video.play().catch(() => toast('Press play to preview.')); video.scrollIntoView({behavior:'smooth', block:'center'}); }
      catch (error) { toast(error.message, true); }
    };
    const save = async () => {
      const values = {...getTrim(), format: $('.export-format', card).value, expected_revision: clip.revision || 0};
      const result = await api('/api/projects/' + project.id + '/clips/' + clip.id, values);
      Object.assign(clip, result.clip, {revision: result.revision, revision_id: result.id});
      $('.save-status', card).textContent = 'Saved revision ' + result.revision;
      return result;
    };
    $('.save-button', card).onclick = async () => { try { await save(); toast('Edits saved.'); } catch (e) { toast(e.message, true); } };
    for (const input of $$('input,select', card)) input.oninput = () => $('.save-status', card).textContent = 'Unsaved changes';
    $('.export-button', card).onclick = async () => {
      try {
        const saved = await save();
        const result = await job(() => api(`/api/projects/${project.id}/export`, {revision_id: saved.id}));
        const link = $('.download-link', card); link.href = result.url; link.download = result.filename; link.hidden = false;
        project = await api(`/api/projects/${project.id}`); renderHistory();
        toast('Your MP4 is ready. Use Download clip to save it.'); link.scrollIntoView({behavior:'smooth', block:'center'});
      } catch (error) { await showProjectError(error); }
    };
  });
}
async function upload(file) {
  if (!file || busy) return;
  if (file.size > settings.max_upload) return toast('Choose a file under 750 MB.', true);
  setBusy(true); $('#dropTitle').textContent = 'Uploading and checking your recording…';
  try {
    if (!project || project.demo || project.media) project = await api('/api/projects', {title:file.name});
    const response = await fetch(`/api/projects/${project.id}/upload`, {method:'POST', headers:{'Content-Type':'application/octet-stream','X-Filename':encodeURIComponent(file.name)}, body:file});
    const result = await response.json(); if (!response.ok) throw new Error(result.error);
    project = result; renderProject(); await refreshProjects();
    $('#editorSection').scrollIntoView({behavior:'smooth', block:'start'}); toast('Recording ready. Find highlights or choose your own timestamps after analysis.');
  } catch (error) { toast(error.message, true); }
  finally { setBusy(false); $('#dropTitle').textContent = 'Drop your recording here'; $('#videoFile').value = ''; }
}
$('#linkButton').onclick = async () => {
  if (busy) return; const url = $('#youtubeUrl').value.trim(); if (!url) return toast('Paste a YouTube video link first.', true);
  setBusy(true);
  try {
    project = await api('/api/projects', {url,title:'YouTube recording'}); renderProject(); await refreshProjects();
    $('#editorSection').scrollIntoView({behavior:'smooth'}); setBusy(false); await findHighlights();
  }
  catch (error) { toast(error.message, true); } finally { setBusy(false); }
};
$('#youtubeUrl').onkeydown = event => { if (event.key === 'Enter') $('#linkButton').click(); };
$('#videoFile').onchange = event => upload(event.target.files[0]);
$('#dropzone').onkeydown = event => { if (!busy && ['Enter',' '].includes(event.key)) { event.preventDefault(); $('#videoFile').click(); } };
for (const type of ['dragenter','dragover']) $('#dropzone').addEventListener(type, event => { event.preventDefault(); $('#dropzone').classList.add('dragging'); });
for (const type of ['dragleave','drop']) $('#dropzone').addEventListener(type, event => { event.preventDefault(); $('#dropzone').classList.remove('dragging'); });
$('#dropzone').addEventListener('drop', event => upload(event.dataTransfer.files[0]));
function switchTab(youtube) { $('#youtubePanel').hidden = !youtube; $('#youtubeTab').classList.toggle('active', youtube); $('#uploadTab').classList.toggle('active', !youtube); $('#youtubeTab').setAttribute('aria-selected', String(youtube)); $('#uploadTab').setAttribute('aria-selected', String(!youtube)); }
$('#youtubeTab').onclick = () => switchTab(true); $('#uploadTab').onclick = () => switchTab(false);
$('#demoButton').onclick = async () => {
  if (busy) return;
  // Put the progress indicator on screen before the first project exists.
  $('#editorSection').hidden = false; $('#progressPanel').scrollIntoView({behavior:'smooth'});
  try { project = await job(() => api('/api/demo', {})); renderProject(); await refreshProjects(); $('#editorSection').scrollIntoView({behavior:'smooth'}); toast('Practice project ready. This is silent generated test footage, not gaming footage.'); }
  catch (error) { $('#editorSection').hidden = !project; toast(error.message, true); }
};
$$('[data-length]').forEach(button => button.onclick = () => { clipLength = Number(button.dataset.length); $$('[data-length]').forEach(b => b.classList.toggle('active', b === button)); });
async function showProjectError(error) {
  if (project?.id) { try { project = await api(`/api/projects/${project.id}`); renderProject(); } catch {} }
  toast(error.message, true);
}
async function findHighlights() {
  if (busy || !project) return;
  const needsImport = !!project.youtube_id && (!project.media || (project.source_kind === 'youtube' && !project.media.has_audio));
  const start = Number($('#importStart').value) * 60;
  if (needsImport && (!Number.isFinite(start) || start < 0)) return toast('Choose a start time of zero or later.', true);
  try {
    project = await job(() => api(`/api/projects/${project.id}/${needsImport ? 'import' : 'analyze'}`, {
      length:clipLength, count:Number($('#clipCount').value), ai:$('#aiReview').checked,
      start, minutes:Number($('#importMinutes').value), profile:$('#gameProfile').value
    }));
    renderProject(); await refreshProjects(); $('#resultsSection').scrollIntoView({behavior:'smooth'});
    toast('Highlights ready. Preview a suggestion, then export your clip.');
  } catch (error) { await showProjectError(error); }
}
$('#analyzeButton').onclick = findHighlights;
$('#importButton').onclick = findHighlights;
$('#studioNav').onclick = () => showView('studio'); $('#projectsNav').onclick = () => { refreshProjects().catch(e => toast(e.message,true)); showView('projects'); };
$('#newProjectButton').onclick = () => { project = null; sessionStorage.removeItem('clipforge-project'); renderProject(); showView('studio'); window.scrollTo({top:0,behavior:'smooth'}); };
$('#aboutButton').onclick = () => $('#aboutDialog').showModal(); $('#closeAbout').onclick = () => $('#aboutDialog').close();
async function init() {
  try {
    settings = await api('/api/status'); $('#systemStatus').textContent = settings.ffmpeg ? 'Local engine ready' : 'FFmpeg needed';
    $('#aiReview').disabled = !settings.ai; $('#aiHint').textContent = settings.ai ? 'Sends sampled frames to OpenAI · API charges apply' : 'Optional · add an API key in .env to enable';
    $('#demoButton').disabled = !settings.ffmpeg;
    await refreshProjects(); setBusy(false);
    const saved = sessionStorage.getItem('clipforge-project');
    const restore = projects.find(p => p.id === saved) || projects.find(p => p.youtube_id && !p.media);
    if (restore) await openProject(restore.id);
    if (!settings.ffmpeg) toast('Install FFmpeg and FFprobe to enable analysis and export.', true);
  } catch (error) { $('#systemStatus').textContent = 'Offline'; toast(error.message,true); }
}
$('#progressPanel').insertAdjacentHTML('beforeend', '<button id="cancelJob" class="secondary" hidden>Cancel processing</button>');
$('#editorSection').insertAdjacentHTML('beforeend', '<section id="historyPanel" class="panel history-panel" hidden><h2>Export history</h2><ul id="exportHistory"></ul><h2>Processing jobs</h2><ul id="jobHistory"></ul></section>');
init();

function renderHistory() {
  $('#historyPanel').hidden = !project;
  if (!project) return;
  $('#exportHistory').innerHTML = (project.exports || []).map(e => '<li><strong>' + esc(e.recipe?.title || 'Clip export') + '</strong> · ' + esc(e.state) + ' · ' + new Date(e.created * 1000).toLocaleString() + (e.recipe?.start != null ? ' · ' + time(e.recipe.start) + '–' + time(e.recipe.end) + ' · ' + esc(e.recipe.format) : ' · Earlier export; settings unavailable') + (['ready','legacy'].includes(e.state) ? ' <a href="' + esc(e.url) + '" download>Download MP4</a>' : '') + '</li>').join('') || '<li>No exports yet. Completed downloads stay here.</li>';
  $('#jobHistory').innerHTML = (project.jobs || []).map(j => '<li><strong>' + esc(j.kind.replaceAll('_', ' ')) + '</strong> · ' + esc(j.state) + ' <span>' + esc(j.message) + '</span>' + (['error','interrupted','cancelled'].includes(j.state) && j.kind !== 'upload' ? ' <button data-retry="' + j.id + '">Retry</button>' : '') + '</li>').join('') || '<li>No processing jobs yet.</li>';
  $$('[data-retry]').forEach(b => b.onclick = async () => {
    if (busy) return;
    try { await job(async () => { await api('/api/jobs/' + b.dataset.retry + '/retry', {}); return {job_id:b.dataset.retry}; }); project = await api('/api/projects/' + project.id); renderProject(); await refreshProjects(); }
    catch (e) { await showProjectError(e); }
  });
}
$('#cancelJob').onclick = async () => { if (currentJob) { try { await api('/api/jobs/' + currentJob + '/cancel', {}); } catch (e) { toast(e.message, true); } } };
