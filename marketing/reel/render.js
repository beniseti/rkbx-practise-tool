// Fotograma a fotograma (30 fps) → frames/ ; luego ffmpeg → reel.mp4
const {chromium}=require('playwright');const fs=require('fs');(async()=>{
const b=await chromium.launch();const p=await b.newPage({viewport:{width:1080,height:1920}});
await p.goto('file://'+__dirname+'/reel.html');await p.evaluate(()=>document.fonts.ready);
fs.mkdirSync(__dirname+'/frames',{recursive:true});const FPS=30,DUR=15;
for(let f=0;f<FPS*DUR;f++){await p.evaluate(t=>render(t),f/FPS);
 await p.screenshot({path:`${__dirname}/frames/${String(f).padStart(4,'0')}.png`})}
await b.close();})();
