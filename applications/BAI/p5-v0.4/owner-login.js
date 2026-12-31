const form=document.getElementById("owner-login");
const input=document.getElementById("owner-password");
const status=document.getElementById("login-status");
const submit=form.querySelector("button");
form.onsubmit=async event=>{
 event.preventDefault();
 if(submit.disabled)return;
 submit.disabled=true;
 status.textContent="正在登入…";
 const phrase=input.value;
 input.value="";
 try{
  const response=await fetch("/login",{method:"POST",headers:{"Content-Type":"application/json"},
   body:JSON.stringify({phrase}),signal:AbortSignal.timeout(8000)});
  if(response.ok){location.reload();return;}
  status.textContent=response.status===409?"登入失敗，請核對管理員密碼。":"登入被拒絕，請確認正在使用本機 BAI 網址。";
 }catch{status.textContent="連線失敗，請確認 BAI 伺服器已啟動。";}
 submit.disabled=false;
 input.focus();
};
