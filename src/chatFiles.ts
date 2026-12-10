import type {ChatImage} from './workspaceApi';

export function readFileBase64(file: File): Promise<string> {
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(String(reader.result).split(',')[1]||'');
    reader.onerror=()=>reject(Error('文件读取失败'));
    reader.readAsDataURL(file);
  });
}

export function imageUrl(image: ChatImage) {
  return `data:${image.mime_type};base64,${image.data}`;
}

// Keep the original until the server acknowledges the exact message. Draft
// metadata stays in localStorage while binary-sized payloads use IndexedDB.
export async function pendingImages(key: string, images?: ChatImage[]|null): Promise<ChatImage[]> {
  const db=await new Promise<IDBDatabase>((resolve,reject)=>{
    const request=indexedDB.open('zhixu-chat-files',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('pending');
    request.onsuccess=()=>resolve(request.result);
    request.onerror=()=>reject(request.error);
  });
  try {
    return await new Promise<ChatImage[]>((resolve,reject)=>{
      const transaction=db.transaction('pending',images===undefined?'readonly':'readwrite');
      const store=transaction.objectStore('pending');
      const request=images===undefined?store.get(key):images===null?store.delete(key):store.put(images,key);
      transaction.oncomplete=()=>resolve(images===undefined?request.result||[]:[]);
      transaction.onabort=()=>reject(transaction.error);
    });
  } finally { db.close(); }
}
