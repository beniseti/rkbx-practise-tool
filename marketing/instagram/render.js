const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();
const p=await b.newPage({viewport:{width:3240,height:1350}});
await p.goto('file://'+__dirname+'/triptico.html');await p.evaluate(()=>document.fonts.ready);
await p.screenshot({path:__dirname+'/triptico_completo.png'});
for(let i=0;i<3;i++)await p.screenshot({path:`${__dirname}/triptico_${i+1}.png`,clip:{x:i*1080,y:0,width:1080,height:1350}});
await b.close();})();
