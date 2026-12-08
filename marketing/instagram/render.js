const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();
for(const [src,suf] of [['triptico.html',''],['triptico.en.html','_en'],['triptico_logo.html','_logo'],['triptico_replay.html','_replay'],['triptico_logo.en.html','_logo_en'],['triptico_replay.en.html','_replay_en']]){
const p=await b.newPage({viewport:{width:3240,height:1350}});
await p.goto('file://'+__dirname+'/'+src);await p.evaluate(()=>document.fonts.ready);
await p.screenshot({path:`${__dirname}/triptico${suf}_completo.png`});
for(let i=0;i<3;i++)await p.screenshot({path:`${__dirname}/triptico${suf}_${i+1}.png`,clip:{x:i*1080,y:0,width:1080,height:1350}});}
await b.close();})();
