import React from 'react';

export const AccountContext=React.createContext<((id:number)=>void)|null>(null);

export function AccountLink({id,name}:{id:number,name:string}){
 const open=React.useContext(AccountContext);
 if(!id||!open)return <>{name}</>;
 return <button type="button" className="textbtn account-link" title="Open supervisor statement"
  onClick={e=>{e.stopPropagation();open(id)}}>{name}</button>
}
