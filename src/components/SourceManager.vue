<script setup lang="ts">
import {ShieldCheck} from 'lucide-vue-next';
import ReadingDrawer from './ReadingDrawer.vue';
import {computed, defineAsyncComponent, nextTick, onDeactivated, reactive, ref, useId, watch} from 'vue';
import {ArrowLeft, ArrowRight, AudioLines, BookOpen, CircleAlert, ClipboardList, Files, FileText, FileType, Image, Link2, Paperclip, Pencil, Upload, X} from 'lucide-vue-next';
import {requireOwner, uploadSourceFile, workspaceApi as api, WorkspaceApiError, type ResearchSource, type SourceImportJob} from '../workspaceApi';
import {useFocusTrap} from '../composables/useFocusTrap';
import {useLearningWorkspace} from '../composables/useLearningWorkspace';
import {accountUser} from '../accountState';

const SourceImportJobs = defineAsyncComponent(() => import('./SourceImportJobs.vue'));
const props = defineProps<{setId:string; selected:string[]; usage?:'notes'; chatDocument?:boolean; disabled?:boolean}>();
const emit = defineEmits<{'update:selected':[ids:string[]]; 'note-selection':[id:string,checked:boolean]; sources:[items:ResearchSource[]]}>();
const formats = [
  {title:'PDF 文档', hint:'普通或扫描 PDF', accept:'.pdf', icon:FileText},
  {title:'Word / PPT', hint:'DOCX、PPTX', accept:'.docx,.pptx', icon:Files},
  {title:'图片文件', hint:'PNG、JPEG、WebP', accept:'.png,.jpg,.jpeg,.webp', icon:Image},
  {title:'纯文本', hint:'TXT、Markdown', accept:'.txt,.md', icon:FileType},
  ...(props.usage==='notes'?[{title:'录音与视频',hint:'本地音视频原文件',accept:'.m4a,.mp3,.wav,.ogg,.weba,.mp4,.mov,.webm',icon:AudioLines}]:[]),
];
const fileTypes = formats.map(format => format.accept).join(',');
const maxFiles = 10, maxBytes = 30 * 1024 * 1024;
const {sets} = useLearningWorkspace();
const setName = computed(() => sets.value.find(set => set.id === props.setId)?.name);
const setPath = computed(() => '/study-sets/' + props.setId);
const headingId = useId();
const open = ref(false), root = ref<HTMLElement|null>(null), scroller = ref<HTMLElement|null>(null);
const page = ref<'add'|'list'>('add'), editing = ref(false), paste = ref(false), dragging = ref(false);
const items = ref<ResearchSource[]>([]), loading = ref(false), listError = ref('');
const saving = ref(false), error = ref('');
const pasted = ref(emptyFields()), fileInput = ref<HTMLInputElement|null>(null);
type FileRow = {
  key:string; name:string; size:number; file:File|null; fields:ReturnType<typeof emptyFields>;
  invalid:string; uploading:boolean; uploadError:string; locked?:boolean; job?:SourceImportJob;
};
const rows = ref<FileRow[]>([]), editingFile = ref<FileRow|null>(null), overflow = ref(0);
const fileDraft = ref(emptyFields());
const draft = computed(() => editingFile.value ? fileDraft.value : pasted.value);
const titleInput = ref<HTMLInputElement|null>(null), textInput = ref<HTMLTextAreaElement|null>(null);
const uploadButton = ref<HTMLButtonElement|null>(null), libraryHeading = ref<HTMLElement|null>(null);
const body = ref<{source:ResearchSource; content:string; next_offset:number|null}|null>(null), reading = ref(false);
const previewRoot = ref<InstanceType<typeof ReadingDrawer>|null>(null);
const command = ref<{data:unknown; key:string}|null>(null);
const importJobs = ref<InstanceType<typeof SourceImportJobs>|null>(null);
const importRefresh = ref(0), queuedIds = reactive(new Set<string>());
const trackedJobs = computed(() => [...new Set([...queuedIds, ...rows.value.flatMap(row => row.job ? [row.job.id] : [])])]);
const count = computed(() => props.selected.length);
const canSave = computed(() => !!command.value || !!(draft.value.title.trim() && (editingFile.value || draft.value.content.trim())));
const ready = computed(() => rows.value.filter(row => !row.invalid && !row.uploadError && row.file && !row.job));
const invalidCount = computed(() => rows.value.filter(row => row.invalid).length);

function emptyFields(title = '') {
  return {title, content:'', url:'', year:'' as number|string, applicability:'', scope:{
    use:'reference', year:'' as number|string, target:'', region:'', role:'', version:'',
    textbook_edition:'', valid_until:'', exam_year:'' as number|string, admission_year:'' as number|string,
    course_year:'' as number|string}};
}

function wireFields(fields:ReturnType<typeof emptyFields>) {
  const {title,url,year,applicability,scope} = fields;
  return {title, url, year:year ? Number(year) : null, applicability, scope:{...scope,
    year:scope.year ? Number(scope.year) : null,
    exam_year:scope.exam_year ? Number(scope.exam_year) : null,
    admission_year:scope.admission_year ? Number(scope.admission_year) : null,
    course_year:scope.course_year ? Number(scope.course_year) : null}};
}

function close() {
  if (!saving.value) open.value = false;
}
useFocusTrap(open, root, close);
onDeactivated(() => { open.value = false; });

async function load() {
  if (loading.value) return;
  loading.value = true;
  listError.value = '';
  try {
    items.value = await api<ResearchSource[]>(setPath.value + '/sources');
  } catch (e) {
    listError.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
watch(items, value => emit('sources', value));
if (props.selected.length && !props.usage) void load();

function show() {
  page.value = 'add';
  open.value = true;
  void load();
}

function showImages(){
  show();
  void nextTick(()=>pick('.png,.jpg,.jpeg,.webp'));
}
defineExpose({show,showImages});

function showPage(view:'add'|'list') {
  page.value = view;
  void nextTick(() => { if (scroller.value) scroller.value.scrollTop = 0; });
}

function showEditor(focusText = false) {
  editing.value = true;
  showPage('add');
  void nextTick(() => (focusText ? textInput.value : titleInput.value)?.focus());
}

function showPaste() {
  const focusText = editing.value && !editingFile.value;
  editingFile.value = null;
  paste.value = true;
  showEditor(focusText);
}

function returnToEntry() {
  editing.value = false;
  editingFile.value = null;
  void nextTick(() => uploadButton.value?.focus());
}

function select(id:string, checked:boolean) {
  if(props.usage==='notes'){emit('note-selection',id,checked);return;}
  const other = props.selected.filter(value => value !== id);
  emit('update:selected', checked ? [...other, id] : other);
}

function pick(accept = fileTypes) {
  const input = fileInput.value;
  if (!input || saving.value || command.value || rows.value.length >= maxFiles) return;
  input.accept = accept;
  input.value = '';
  input.click();
}

function choose(files:FileList|null) {
  if (!files?.length || saving.value || command.value) return;
  error.value = '';
  const count = Math.min(maxFiles - rows.value.length, files.length);
  overflow.value = files.length - count;
  let inherit = !rows.value.length && paste.value;
  for (let index=0; index<count; index++) {
    const file = files[index], invalid = fileIssue(file), name = file.name;
    const fields = inherit && !invalid
      ? {...pasted.value, title:pasted.value.title.trim() || name.slice(0,200), scope:{...pasted.value.scope}}
      : emptyFields(name.slice(0,200));
    if (!invalid) inherit = false;
    rows.value.push({key:crypto.randomUUID(), name, size:file.size, fields, invalid,
      file:invalid ? null : file, uploading:false, uploadError:''});
  }
  returnToEntry();
}

function fileFormat(name:string) {
  return formats.find(format => format.accept.split(',').some(extension => name.toLowerCase().endsWith(extension)));
}

function fileIssue(file:File) {
  if (file.size > maxBytes) return '超过 30 MB，请拆分后重新添加';
  if (!file.size) return '文件为空，请选择有内容的文件';
  if (!fileFormat(file.name)) return '文件格式不支持';
  if (file.name.length > 250) return '文件名超过 250 字符，请缩短后重新添加';
  return '';
}

function fileSize(size:number) {
  if (size >= 1024*1024) return (size / (1024*1024)).toFixed(1) + ' MB';
  return size >= 1024 ? Math.round(size / 1024) + ' KB' : size + ' B';
}

function rowStatus(row:FileRow) {
  if (row.invalid) return '无法导入';
  if (row.uploading) return '正在上传';
  if (row.uploadError) return '上传失败';
  if (!row.job) return '待导入';
  return ({queued:'已上传 · 等待解析', running:'正在解析', succeeded:'已导入', failed:'导入失败', cancelled:'已停止'} as Record<string,string>)[row.job.status] || row.job.status;
}

function rowDetail(row:FileRow) {
  if (row.invalid || row.uploadError) return row.invalid || row.uploadError;
  const error = row.job?.error;
  return typeof error === 'string' ? error : error?.message;
}

function editRow(row:FileRow) {
  editingFile.value = row;
  fileDraft.value = {...row.fields, scope:{...row.fields.scope}};
  showEditor();
}

function drop(event:DragEvent) {
  dragging.value = false;
  choose(event.dataTransfer?.files ?? null);
}

function clearRows(row?:FileRow) {
  rows.value = row ? rows.value.filter(item => item !== row) : rows.value.filter(item => !item.job);
  overflow.value = 0;
}

async function uploadRows(batch:FileRow[]) {
  if (saving.value || !batch.length) return;
  saving.value = true;
  const path = setPath.value, owner = accountUser.value?.id || '';
  try {
    for (const row of batch) {
      const file = row.file;
      if (!file) continue;
      row.uploading = true;
      row.uploadError = '';
      try {
        requireOwner(owner);
        row.job = await uploadSourceFile(path, file, {...wireFields(row.fields), filename:row.name, ...(props.usage==='notes'||props.chatDocument?{keep_original:true}:{}),...(props.chatDocument?{chat_document:true}:{})}, row.key);
        row.file = null;
        queuedIds.add(row.job.id);
        importRefresh.value++;
      } catch (e) {
        row.uploadError = (e as Error).message;
        row.locked = !(e instanceof WorkspaceApiError && e.status < 500);
      } finally {
        row.uploading = false;
      }
    }
  } finally {
    saving.value = false;
  }
}

function updateJobs(jobs:SourceImportJob[]) {
  for (const row of rows.value) {
    const latest = jobs.find(job => job.id === row.job?.id);
    if (latest && latest.revision >= (row.job?.revision ?? 0)) row.job = latest;
  }
}

function previewImported(source:ResearchSource) {
  showPage('list');
  void read(source);
}

function revealInvalid(event:Event) {
  let details = (event.target as HTMLElement).closest('details');
  while (details) {
    details.open = true;
    details = details.parentElement?.closest('details') ?? null;
  }
}

async function save() {
  if (saving.value || !canSave.value) return;
  if (editingFile.value) {
    editingFile.value.fields = fileDraft.value;
    editingFile.value.uploadError = '';
    returnToEntry();
    return;
  }
  saving.value = true;
  error.value = '';
  try {
    if (!command.value) {
      command.value = {key:crypto.randomUUID(), data:{...wireFields(pasted.value), content:pasted.value.content}};
    }
    const saved = await api<ResearchSource>(setPath.value + '/sources', 'POST', command.value.data, command.value.key);
    items.value = [saved, ...items.value.filter(source => source.id !== saved.id)];
    command.value = null;
    pasted.value = emptyFields();
    editing.value = paste.value = false;
    body.value = null;
    showPage('list');
    void nextTick(() => libraryHeading.value?.focus({preventScroll:true}));
    if (props.usage === 'notes') select(saved.id, true);
    else await read(saved);
  } catch (e) {
    error.value = (e as Error).message;
    if (e instanceof WorkspaceApiError && e.status < 500) command.value = null;
  } finally {
    saving.value = false;
  }
}

function imported(id:string, source:ResearchSource) {
  items.value = [source, ...items.value.filter(item => item.id !== source.id)];
  if (queuedIds.delete(id)) {
    if (props.usage === 'notes' || props.chatDocument) select(source.id, true);
    else if (!editing.value && rows.value.length === 1 && rows.value[0].job?.id === id) previewImported(source);
    else if (page.value === 'list' && !rows.value.some(row => row.job?.id === id)) void read(source);
  }
}

async function read(source:ResearchSource, more = false) {
  reading.value = true;
  error.value = '';
  try {
    const offset = more ? body.value?.next_offset ?? 0 : 0;
    const value = await api<{source:ResearchSource; content:string; next_offset:number|null}>(
      setPath.value + '/sources/' + source.id + '?offset=' + offset);
    body.value = {...value, content:(more ? body.value?.content ?? '' : '') + value.content};
    if (!more) {
      await nextTick();
      if (page.value === 'list' && previewRoot.value) {
        void previewRoot.value.show();
      }
    }
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    reading.value = false;
  }
}
</script>

<template>
  <slot name="trigger" :show="show">
    <button type="button" class="source-manager-button" :disabled="disabled" @click="show">
      <Paperclip :size="14"/>资料{{ count ? '（' + count + '）' : '' }}
    </button>
  </slot>
  <Teleport to="body">
    <div v-if="open" class="source-manager-backdrop" @click.self="close">
      <section ref="root" class="source-manager-dialog" role="dialog" aria-modal="true" :aria-labelledby="headingId">
        <header class="source-manager-header">
          <h2 :id="headingId">添加学习资料</h2>
          <button class="icon-button source-manager-close" type="button" aria-label="关闭学习资料" :disabled="saving" @click="close"><X :size="26"/></button>
        </header>
        <div ref="scroller" class="source-manager-content">
          <div class="source-set-bar">
            <BookOpen class="source-set-icon" :stroke-width="1.65" aria-hidden="true"/>
            <div class="source-set-label"><span>当前学习集</span><strong>{{ setName }}</strong></div>
            <button type="button" :disabled="saving" @click="showPage(page === 'list' ? 'add' : 'list')">
              <ArrowLeft v-if="page === 'list'" :size="21"/>{{ page === 'list' ? '返回添加页' : '已添加资料' }}<ArrowRight v-if="page === 'add'" :size="21"/>
            </button>
          </div>
          <p v-if="error" class="workspace-error" role="alert">{{ error }}</p>
          <input ref="fileInput" type="file" :accept="fileTypes" multiple hidden @change="choose(($event.target as HTMLInputElement).files)">

          <div v-show="page === 'add'">
            <div v-if="!editing" class="source-add-options">
              <div class="source-file-drop" :class="{'is-dragging':dragging,'source-drop-compact':rows.length}" @dragover.prevent="dragging = true" @dragleave="dragging = false" @drop.prevent="drop">
                <div class="source-tray" aria-hidden="true"><span class="source-tray-paper"></span><span class="source-tray-front"></span><span class="source-tray-rays"></span></div>
                <div class="source-drop-copy">
                  <h3>上传学习资料</h3>
                  <p>也可以将文件拖到这里</p>
                  <small>每批最多 10 个，单个最大 30 MB、50 万字符</small>
                </div>
                <button ref="uploadButton" type="button" class="button primary source-upload-button" :disabled="saving || !!command || rows.length >= maxFiles" @click="pick()"><Upload :stroke-width="1.8"/>{{ rows.length ? '继续添加文件' : '选择文件' }}</button>
              </div>
              <div class="source-format-list" aria-label="按格式选择文件" role="group">
                <button v-for="format in formats" :key="format.title" class="source-option" type="button" :disabled="saving || !!command || rows.length >= maxFiles" @click="pick(format.accept)">
                  <component :is="format.icon" class="source-option-icon" :stroke-width="1.55" aria-hidden="true"/>
                  <span class="source-option-copy"><strong>{{ format.title }}</strong><small>{{ format.hint }}</small></span>
                </button>
              </div>
              <template v-if="rows.length">
                <section class="source-batch" aria-label="已选文件">
                  <header><h3>已选文件</h3><span>{{ rows.length }} / {{ maxFiles }}</span></header>
                  <p v-if="overflow" class="source-batch-overflow" role="alert">本批最多 {{ maxFiles }} 个，另有 {{ overflow }} 个文件未添加。</p>
                  <ul>
                    <li v-for="row in rows" :key="row.key" class="source-batch-row" :class="{'has-error':rowDetail(row)}">
                      <div class="source-batch-name" :title="row.name">
                        <component :is="fileFormat(row.name)?.icon || FileText" :size="28" :stroke-width="1.55" aria-hidden="true"/>
                        <span><strong>{{ row.fields.title }}</strong><small v-if="row.fields.title !== row.name">{{ row.name }}</small></span>
                      </div>
                      <span class="source-batch-size">{{ fileSize(row.size) }}</span>
                      <div class="source-batch-status">
                        <CircleAlert v-if="rowDetail(row)" :size="19" aria-hidden="true"/>
                        <span><strong role="status">{{ rowStatus(row) }}</strong><small v-if="rowDetail(row)" role="alert">{{ rowDetail(row) }}</small></span>
                      </div>
                      <div class="source-batch-actions">
                        <button v-if="row.file && !row.locked && !row.job" type="button" :aria-label="'改名 ' + row.name" :disabled="saving" @click="editRow(row)"><Pencil :size="17"/>改名</button>
                        <button v-if="row.uploadError" type="button" :disabled="saving" @click="uploadRows([row])">重试上传</button>
                        <button v-if="row.job?.status === 'failed' || row.job?.status === 'cancelled'" type="button" :disabled="saving" @click="importJobs?.retry(row.job)">重试导入</button>
                        <button v-if="row.job?.result?.source" type="button" :disabled="saving" @click="previewImported(row.job.result.source)">查看原文</button>
                        <button type="button" :aria-label="'移除 ' + row.name" :disabled="saving" @click="clearRows(row)"><X :size="19"/></button>
                      </div>
                    </li>
                  </ul>
                </section>
                <footer class="source-batch-footer">
                  <div>
                    <p>{{ ready.length }} 个可导入<span v-if="invalidCount">，{{ invalidCount }} 个文件需处理</span></p>
                    <button type="button" class="text-link" :disabled="saving || !!command" @click="showPaste">{{ paste ? '继续粘贴原文' : '粘贴原文' }}</button>
                    <button v-if="rows.some(row => row.job)" type="button" class="text-link" :disabled="saving" @click="clearRows()">移除已上传项</button>
                  </div>
                  <button type="button" class="button primary" :disabled="saving || !ready.length" @click="uploadRows(ready)">导入 {{ ready.length }} 个文件</button>
                </footer>
              </template>
              <template v-else>
                <button class="source-option source-paste-option" type="button" :disabled="!!command" @click="showPaste">
                  <ClipboardList class="source-option-icon" :stroke-width="1.55" aria-hidden="true"/>
                  <span class="source-option-copy"><strong>粘贴原文</strong><small>适合考纲、课程目录和岗位要求</small></span><ArrowRight :size="22"/>
                </button>
                <button v-if="paste" type="button" class="text-link source-resume" @click="showEditor()">继续填写</button>
                <p class="source-web-hint"><Link2 :size="20"/>公开网页链接可直接发给 AI 读取</p>
              </template>
            </div>

            <form v-else class="source-manager-form" @submit.prevent="save" @invalid.capture="revealInvalid">
              <button class="source-back-link" type="button" :disabled="saving" @click="returnToEntry"><ArrowLeft :size="18"/>返回添加入口</button>
              <fieldset :disabled="saving || !!command">
                <div v-if="editingFile" class="source-chosen-file"><FileText :size="23" aria-hidden="true"/><strong>{{ editingFile.name }}</strong></div>
                <button v-else type="button" class="source-back-link" :disabled="rows.length >= maxFiles" @click="pick()"><Upload :size="16"/>选择文件</button>
                <label>资料名称<input ref="titleInput" v-model="draft.title" required maxlength="200"></label>
                <label v-if="!editingFile">原文<textarea ref="textInput" v-model="draft.content" rows="5" maxlength="500000" placeholder="粘贴考纲、课程目录、岗位要求等原文"></textarea></label>
                <details data-disclosure="section" v-fold class="source-manager-fields">
                  <summary tabindex="0"><FileText :size="16" aria-hidden="true" class="disclosure-icon"/>更多资料信息</summary>
                  <label>来源链接（可选）<input v-model="draft.url" type="url" maxlength="2000"></label>
                  <label>出版或资料年份（可选）<input v-model="draft.year" type="number" min="1900" max="9999"></label>
                  <label>适用范围（可选）<input v-model="draft.applicability" maxlength="300" placeholder="如学校、专业、岗位或教材版本"></label>
                  <details data-disclosure="inline" v-fold class="source-manager-fields">
                    <summary tabindex="0"><ShieldCheck :size="16" aria-hidden="true" class="disclosure-icon"/>声明适用范围（可选）</summary>
                    <p>资料年代与适用考试年份分别填写。声明匹配不等于官方要求已核验；不确定的项目留空。</p>
                    <label>资料用途<select v-model="draft.scope.use" aria-label="资料用途"><option value="reference">通用参考</option><option value="requirements">考试或岗位要求</option></select></label>
                    <label>适用考试年份<input v-model="draft.scope.year" type="number" min="1900" max="9999"></label>
                    <label>考试或技能目标<input v-model="draft.scope.target" maxlength="120"></label>
                    <label>适用地区<input v-model="draft.scope.region" maxlength="120"></label>
                    <label>适用岗位<input v-model="draft.scope.role" maxlength="120"></label>
                    <label>适用版本<input v-model="draft.scope.version" maxlength="120"></label>
                    <label>参加考试年<input v-model="draft.scope.exam_year" type="number" min="1900" max="9999"></label>
                    <label>招生年<input v-model="draft.scope.admission_year" type="number" min="1900" max="9999"></label>
                    <label>课程年份<input v-model="draft.scope.course_year" type="number" min="1900" max="9999"></label>
                    <label>教材版次<input v-model="draft.scope.textbook_edition" maxlength="120"></label>
                    <label>声明有效期至<input v-model="draft.scope.valid_until" type="date"></label>
                  </details>
                </details>
              </fieldset>
              <div class="source-form-actions">
                <button class="button primary" :disabled="saving || !canSave">{{ saving ? '正在保存…' : command ? '重试保存' : editingFile ? '保存资料信息' : usage === 'notes' ? '保存并关联笔记' : '保存并预览' }}</button>
              </div>
            </form>
          </div>

          <section v-show="page === 'list'" class="source-library" aria-label="已添加资料">
            <h3 ref="libraryHeading" tabindex="-1">已添加资料</h3>
            <p class="source-field-hint">{{ usage === 'notes' ? '勾选笔记引用的资料。引用文字会与原文核对。' : '勾选用于本轮对话的资料。正式计划仍需确认。' }}</p>
            <p v-if="listError" class="workspace-error" role="alert">{{ listError }}</p>
            <button v-if="listError" class="text-link" type="button" @click="load">重新读取列表</button>
            <p v-if="loading" role="status">正在读取资料…</p>
            <div class="source-manager-list">
              <article v-for="source in items" :key="source.id">
                <label>
                  <input type="checkbox" :aria-label="'使用资料：' + source.title" :disabled="!source.content_chars&&usage!=='notes'&&!(chatDocument&&source.has_original)" :checked="selected.includes(source.id)" @change="select(source.id, ($event.target as HTMLInputElement).checked)">
                  <span><strong>{{ source.title }}</strong><small>{{ source.content_chars ? '原文 ' + source.content_chars + ' 字符' : '仅摘要，不能作为完整规划依据' }} · 材料年份：{{ source.year || '待核对' }}</small></span>
                </label>
                <button type="button" class="text-link" :disabled="reading" @click="read(source)">查看原文</button>
              </article>
              <p v-if="!loading && !listError && !items.length" class="source-library-empty">尚未添加资料。也可以将公开网页链接直接发给 AI 读取。</p>
            </div>
            <ReadingDrawer :title="body.source.title" v-if="body" :key="body.source.id" ref="previewRoot" class="source-manager-original">
              <template #trigger>{{ body.source.title }} · 原文预览</template>
              <p v-if="!body.source.content_chars">{{ body.source.summary ? '仅搜索摘要：' + body.source.summary : '当前资料只有题录' }}</p>
              <p v-if="body.source.pages?.some(page => page.ocr)">含 OCR 识别文字，请在引用前核对。</p>
              <pre>{{ body.content }}</pre>
              <button v-if="body.next_offset !== null" class="text-link" :disabled="reading" type="button" @click="read(body.source, true)">继续读取原文</button>
              <button v-if="(body.source.content_chars||usage==='notes'||chatDocument&&body.source.has_original) && !selected.includes(body.source.id)" type="button" class="button secondary" @click="select(body.source.id, true)">{{ usage === 'notes' ? '关联笔记' : '用于本轮' }}</button>
            </ReadingDrawer>
            <SourceImportJobs ref="importJobs" :set-id="setId" :refresh="importRefresh" :tracked="trackedJobs" @completed="imported" @queued="id => queuedIds.add(id)" @updated="updateJobs" @problem="error = $event"/>
          </section>
        </div>
      </section>
    </div>
  </Teleport>
</template>
