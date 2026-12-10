import MarkdownIt,{type StateInline,type StateBlock} from 'markdown-it';
import katex from 'katex';
import DOMPurify from 'dompurify';

const md=new MarkdownIt({html:false,breaks:true,linkify:true,typographer:false,maxNesting:40});
const escape=(text:string)=>md.utils.escapeHtml(text);
const escaped=(src:string,pos:number)=>{let n=0;while(pos>0&&src[--pos]==='\\')n++;return n%2===1;};
function closing(src:string,delimiter:string,start:number,end=src.length){
 let i=start;while((i=src.indexOf(delimiter,i))>=0&&i<end){if(!escaped(src,i))return i;i+=delimiter.length;}return -1;
}
function formula(raw:string,body:string,display:boolean){
 if(body.length>12000)return `<span class="ai-math-fallback">${escape(raw)}</span>`;
 try{return katex.renderToString(body,{displayMode:display,throwOnError:true,trust:false,strict:'ignore',maxExpand:200,maxSize:20,macros:{},output:'htmlAndMathml'});}
 catch{return `<span class="ai-math-fallback">${escape(raw)}</span>`;}
}
function inlineMath(state:StateInline,silent:boolean){
 const start=state.pos,src=state.src;let open='',close='',display=false;
 if(src.startsWith('$$',start)){open=close='$$';display=true;}
 else if(src[start]==='$'){open=close='$';if(/\s/.test(src[start+1]||' ')||src[start+1]==='$')return false;}
 else if(src.startsWith('\\(',start)){open='\\(';close='\\)';}
 else if(src.startsWith('\\[',start)){open='\\[';close='\\]';display=true;}
 else return false;
 const end=closing(src,close,start+open.length,state.posMax);
 if(end>=0&&open==='$'&&(/\s/.test(src[end-1]||' ')||/\d/.test(src[end+1]||'')))return false;
 if(silent)return end>=0;
 if(end<0){const token=state.push('math_pending','',0);token.content=src.slice(start,state.posMax);state.pos=state.posMax;return true;}
 const token=state.push('math_inline','',0);token.content=src.slice(start+open.length,end);token.meta={raw:src.slice(start,end+close.length),display};state.pos=end+close.length;return true;
}
function blockMath(state:StateBlock,start:number,end:number,silent:boolean){
 if(state.sCount[start]-state.blkIndent>=4)return false;
 const pos=state.bMarks[start]+state.tShift[start],line=state.src.slice(pos,state.eMarks[start]);
 const open=line.startsWith('$$')?'$$':line.startsWith('\\[')?'\\[':'';if(!open)return false;
 const close=open==='$$'?'$$':'\\]';let last=start,body=line.slice(open.length),index=closing(body,close,0);
 while(index<0&&last+1<end){last++;body+='\n'+state.src.slice(state.bMarks[last]+state.tShift[last],state.eMarks[last]);index=closing(body,close,0);}
 if(index<0||body.slice(index+close.length).trim())return false;
 if(silent)return true;
 const token=state.push('math_block','div',0);token.block=true;token.map=[start,last+1];token.content=body.slice(0,index);token.meta={raw:open+body.slice(0,index)+close};state.line=last+1;return true;
}
md.inline.ruler.before('escape','study_math',inlineMath);
md.block.ruler.before('fence','study_math_block',blockMath,{alt:['paragraph','reference','blockquote','list']});
md.renderer.rules.math_inline=(tokens,i)=>`<span class="${Boolean(tokens[i].meta?.display)?'ai-math-display':'ai-math-inline'}">${formula(String(tokens[i].meta?.raw||tokens[i].content),tokens[i].content,Boolean(tokens[i].meta?.display))}</span>`;
md.renderer.rules.math_block=(tokens,i)=>`<div class="ai-math-display">${formula(String(tokens[i].meta?.raw||tokens[i].content),tokens[i].content,true)}</div>\n`;
md.renderer.rules.math_pending=(tokens,i)=>`<span class="ai-math-pending">${escape(tokens[i].content)}</span>`;
md.renderer.rules.image=(tokens,i)=>escape(tokens[i].content||'图片'); // No unexpected external resource fetches.
md.renderer.rules.table_open=()=>'<div class="ai-table-scroll" tabindex="0" role="region" aria-label="回复表格"><table>';
md.renderer.rules.table_close=()=>'</table></div>\n';
const link=md.renderer.rules.link_open||((tokens,i,options,_env,self)=>self.renderToken(tokens,i,options));
md.renderer.rules.link_open=(tokens,i,options,env,self)=>{tokens[i].attrSet('rel','noopener noreferrer');tokens[i].attrSet('target','_blank');tokens[i].attrJoin('class','action-source-link');return link(tokens,i,options,env,self);};

export function renderAiMessage(source:string):string{
 try{return DOMPurify.sanitize(md.render(source),{USE_PROFILES:{html:true,svg:true,mathMl:true},FORBID_TAGS:['script','iframe','object','embed','form','input','button','textarea','style','foreignObject','annotation-xml'],ALLOW_DATA_ATTR:false,SANITIZE_NAMED_PROPS:true,ADD_ATTR:['target'],ALLOW_UNKNOWN_PROTOCOLS:false});}
 catch{return `<p>${escape(source)}</p>`;}
}
