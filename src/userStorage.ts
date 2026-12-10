/** Keep browser drafts private to the signed-in workspace; local mode retains old keys. */
let user='';
export function configureStorageUser(value:string){user=value;}
export function userStorageKey(key:string){return user?'zhixu.account.'+user+':'+key:key;}
export const userStorage={
 getItem:(key:string)=>localStorage.getItem(userStorageKey(key)),
 setItem:(key:string,value:string)=>localStorage.setItem(userStorageKey(key),value),
 removeItem:(key:string)=>localStorage.removeItem(userStorageKey(key)),
};
