<script setup lang="ts">
import {onMounted,ref,watch} from 'vue';
import {ChevronDown,ExternalLink} from 'lucide-vue-next';
import ModelLogo from './ModelLogo.vue';
import {providers,loadModels,changeKey,catalogError,type Provider} from '../personalModels';
import {accountUser} from '../accountState';
const editing=ref(''),key=ref(''),busy=ref(false),confirmRemove=ref(false),error=ref('');
const links:Record<string,string>={deepseek:'https://platform.deepseek.com/api_keys',qwen:'https://bailian.console.aliyun.com/cn-beijing/model/settings/api-key',kimi:'https://platform.kimi.com/console/api-keys',glm:'https://bigmodel.cn/usercenter/proj-mgmt/apikeys',doubao:'https://ark.volcengine.com/region:cn-beijing/apiKey'};
function open(id:string){editing.value=editing.value===id?'':id;key.value='';error.value='';confirmRemove.value=false;}
async function save(p:Provider,remove=false){
  if(busy.value)return;
  if(remove&&!confirmRemove.value){confirmRemove.value=true;return;}
  busy.value=true;error.value='';
  try{await changeKey(p,remove?undefined:key.value.trim());open('');}
  catch(e){error.value=(e as Error).message;await loadModels(true);}
  finally{busy.value=false;}
}
onMounted(()=>loadModels(true));watch(()=>accountUser.value?.id,()=>{open('');void loadModels(true);});
</script>
<template><section class="panel preference-card model-keys" aria-label="模型与密钥">
  <h3>服务商密钥</h3><p>管理当前空间的 API Key。验证成功的模型会出现在 AI 对话里。</p>
  <p v-if="catalogError" role="alert">{{ catalogError }} <button type="button" @click="loadModels(true)">重试</button></p>
  <div v-for="p in providers" :key="p.id" class="vendor">
    <button class="vendor-row" type="button" :aria-expanded="editing===p.id" :disabled="busy" @click="open(p.id)">
      <ModelLogo :provider="p.id"/><span class="vendor-label"><strong>{{ p.name }}</strong><small>{{ p.suffix?'•••• '+p.suffix+' · '+p.count+' 个模型':'未配置' }}</small></span>
      <span>{{ p.suffix?'管理':'添加' }}</span><ChevronDown :size="14"/>
    </button>
    <form v-if="editing===p.id" @submit.prevent="save(p)">
      <div class="field-top"><label :for="'key-'+p.id">API Key</label><a :href="links[p.id]" target="_blank" rel="noopener noreferrer">去官网创建 <ExternalLink :size="12"/></a></div>
      <input :id="'key-'+p.id" v-model="key" type="password" autocomplete="off" spellcheck="false" maxlength="2048" :placeholder="p.suffix?'输入新密钥':'粘贴此服务商的 API Key'" :disabled="busy">
      <small v-if="['qwen','glm','doubao'].includes(p.id)">保存时将对每个候选型号发送一次极短请求验证权限，按服务商规则计费。</small>
      <p v-if="error" role="alert">{{ error }}</p>
      <div class="key-actions"><button v-if="p.suffix" class="text-link remove-key" type="button" :disabled="busy" @click="save(p,true)">{{ confirmRemove?'确认移除':'移除' }}</button><button type="button" class="button secondary" :disabled="busy" @click="open('')">取消</button><button class="button primary" :disabled="busy||key.trim().length<8">{{ busy?'正在核验…':'验证并保存' }}</button></div>
    </form>
  </div>
</section></template>
<style scoped>
.model-keys{min-width:0}.model-keys p,.model-keys small{color:var(--muted)}.vendor{border-top:1px solid var(--border)}.vendor-row{display:flex;gap:9px;align-items:center;width:100%;min-height:44px;text-align:left;color:var(--text)}.vendor-row strong{flex:1}.vendor-row .model-logo{width:24px;height:24px}.vendor-row span,.vendor-row small{font-size:12px}.vendor-row[aria-expanded=true]>svg{transform:rotate(180deg)}.vendor form{margin:0 0 12px 33px}.field-top,.key-actions{display:flex;align-items:center;gap:8px;justify-content:space-between}.field-top a{display:flex;align-items:center;gap:4px;font-size:12px}.vendor input{width:100%;margin:6px 0}.key-actions{justify-content:flex-end;margin-top:8px}.remove-key{margin-right:auto}.model-keys [role=alert]{color:var(--danger,var(--text))}.vendor form>small{font-size:11px}
</style>
