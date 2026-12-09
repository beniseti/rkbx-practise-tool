// Versión 3:4 (1080 × 1440), el formato que usa ahora la cuadrícula del perfil de Instagram:
// así no recorta los bordes y las tres piezas casan al ponerse una junto a otra.
const {chromium}=require('playwright');const fs=require('fs');(async()=>{const b=await chromium.launch();
fs.mkdirSync(__dirname+'/cuadricula',{recursive:true});
for(const [src,suf] of [['triptico.en.html','app'],['triptico_logo.en.html','logo'],['triptico_pasos.en.html','pasos'],['triptico_replay.en.html','replay']]){
const p=await b.newPage({viewport:{width:3240,height:1440}});
await p.goto('file://'+__dirname+'/'+src);
await p.addStyleTag({content:'body{height:1440px!important}.p,.logo{height:1440px!important}'});
await p.evaluate(()=>document.fonts.ready);
await p.screenshot({path:`${__dirname}/cuadricula/${suf}_completo.png`});
for(let i=0;i<3;i++)await p.screenshot({path:`${__dirname}/cuadricula/${suf}_${i+1}.png`,clip:{x:i*1080,y:0,width:1080,height:1440}});}
await b.close();})();
