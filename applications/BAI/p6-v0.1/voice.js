// Only speak chapter/verse notation following a Bible book, never times or ratios.
const books = "創世記 出埃及記 利未記 民數記 申命記 約書亞記 士師記 路得記 撒母耳記上 撒母耳記下 列王紀上 列王紀下 歷代志上 歷代志下 以斯拉記 尼希米記 以斯帖記 約伯記 詩篇 箴言 傳道書 雅歌 以賽亞書 耶利米書 耶利米哀歌 以西結書 但以理書 何西阿書 約珥書 阿摩司書 俄巴底亞書 約拿書 彌迦書 那鴻書 哈巴谷書 西番雅書 哈該書 撒迦利亞書 瑪拉基書 馬太福音 馬可福音 路加福音 約翰福音 使徒行傳 羅馬書 哥林多前書 哥林多後書 加拉太書 以弗所書 腓立比書 歌羅西書 帖撒羅尼迦前書 帖撒羅尼迦後書 提摩太前書 提摩太後書 提多書 腓利門書 希伯來書 雅各書 彼得前書 彼得後書 約翰一書 約翰二書 約翰三書 猶大書 啟示錄".split(" ");
const reference = new RegExp("("+books.join("|")+")\\s*([0-9０-９]{1,3})\\s*[:：]\\s*([0-9０-９]{1,3})(?:\\s*[-–—~～至]\\s*([0-9０-９]{1,3}))?", "g");

export function speechText(text,language){
 if(language!=="zh-Hant")return text;
 return text.replace(reference,(_,book,chapter,verse,end)=>
  book+chapter+"章"+verse+(end?"至"+end:"")+"節");
}

/** Browser speech with explicit voice selection. The browser reports availability and utterance events. */
export function createVoice(synth,Utterance,onState){
 let current=null,timer=null;
 function clear(){clearTimeout(timer);timer=null;}
 function stop(){
  clear();
  if(current){
   current=null;synth.cancel();
   onState("READY");
  }
 }
 function choices(language){
  if(!synth||!Utterance)return [];
  return synth.getVoices().filter(voice=>(language==="en"?
   /^en(?:[-_]|$)/i.test(voice.lang):/^(?:zh|cmn|yue)(?:[-_]|$)/i.test(voice.lang)))
   .sort((a,b)=>rank(b,language)-rank(a,language));
 }
 function rank(voice,language){
  const tag=voice.lang.toLowerCase().replaceAll("_","-");
  return (language==="en"?+(tag==="en-us"):2*+(/-(tw|hant)(-|$)/.test(tag))+ +(/-hk(-|$)/.test(tag)))*2
     + +(voice.localService===true);
 }
 function status(language){
  if(current)return;
  if(!synth||!Utterance)onState("ERROR","voice_unsupported");
  else if(!choices(language).length)onState("ERROR","voice_missing");
  else onState("READY");
 }
 function speak(answer,language,selected){
  stop();
  if(typeof answer!=="string"||!answer.trim())return false;
  if(!synth||!Utterance){onState("ERROR","voice_unsupported");return false;}
  const candidates=choices(language);
  const voice=selected?candidates.find(option=>option.voiceURI===selected):candidates.find(option=>option.localService!==false);
  if(selected&&!voice){onState("ERROR","voice_missing");return false;}
  if(!voice){onState("ERROR","voice_missing");return false;}
  const utterance=new Utterance(speechText(answer,language));
  utterance.voice=voice;utterance.lang=voice.lang;utterance.rate=.88;
  current=utterance;
  function end(state,code,detail){
   if(current!==utterance)return;
   clear();current=null;onState(state,code,detail);
  }
  utterance.onstart=()=>{if(current===utterance){clear();onState("SPEAKING");}};
  utterance.onend=()=>end("FINISHED");
  utterance.onerror=event=>end("ERROR","voice_error",event.error);
  onState("READY","queued");
  timer=setTimeout(()=>{
   if(current===utterance){end("ERROR","voice_no_start");synth.cancel();}
  },5500);
  try{
   // Keep speak synchronous with the Replay button's activation.
   synth.speak(utterance);
   return true;
  }catch{end("ERROR","voice_error");return false;}
 }
 return {speak,stop,status,choices};
}
