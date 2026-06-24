const API='http://localhost:8000';
const THR=0.80;
let hist=[],selFiles=[],lastUpload=null,curP='sbert_mt5',curUP='sbert_mt5';
const KTRSEDIA={PKN:[1,4,6],IPA:[4,5,6],IPS:[4,5,6]};
const KL={1:'I',2:'II',3:'III',4:'IV',5:'V',6:'VI'};

function sw(i){
  ['t0','t1','t2','t3','t4'].forEach(function(id,j){
    document.getElementById(id).classList.toggle('on',j===i);
    document.getElementById('tb'+j).classList.toggle('on',j===i);
  });
}

function upKelas(kId,mId){
  var m=document.getElementById(mId).value;
  var el=document.getElementById(kId);
  var all=m==='PKN'?[1,2,3,4,5,6]:[4,5,6];
  el.innerHTML=all.map(function(v){return '<option value="'+v+'">Kelas '+KL[v]+'</option>';}).join('');
  var info=document.getElementById('kelasInfo');
  if(info){var av=KTRSEDIA[m]||all;info.textContent=m+': '+av.map(function(v){return KL[v];}).join(',');}
  showKelasWarn(kId,mId);
}

function showKelasWarn(kId,mId){
  var w=document.getElementById('kelasWarn');
  if(!w)return;
  w.style.display='none';
  w.textContent='';
}

function autoNum(e,id){
  if(e.key!=='Enter')return;
  var ta=document.getElementById(id);
  var val=ta.value,pos=ta.selectionStart;
  var lines=val.substring(0,pos).split('\n');
  var last=lines[lines.length-1].trim();
  var m=last.match(/^(\d+)[.)\s]/);
  if(m){
    e.preventDefault();
    var ins='\n'+(parseInt(m[1])+1)+'. ';
    ta.value=val.substring(0,pos)+ins+val.substring(pos);
    var np=pos+ins.length;
    ta.setSelectionRange(np,np);
    updC(id,id==='soal'?'soalCount':'jawCount',id==='soal'?1000:800);
  }
}

function updC(iId,cId,max){
  var el=document.getElementById(iId);
  var cn=document.getElementById(cId);
  if(!el||!cn)return;
  var len=el.value.length;
  cn.textContent=len+'/'+max;
  cn.classList.toggle('warn',len>max*0.8);
  cn.classList.toggle('danger',len>=max);
}

function selP(p){
  curP=p;
  document.getElementById('pc1').classList.toggle('sel',p==='sbert_mt5');
  document.getElementById('pc2').classList.toggle('sel',p==='mt5_langsung');
  document.getElementById('pc2').classList.toggle('p2',p==='mt5_langsung');
  document.getElementById('btnE').className='btn'+(p==='mt5_langsung'?' p2':'');
}

function selUP(p){
  curUP=p;
  document.getElementById('upc1').classList.toggle('sel',p==='sbert_mt5');
  document.getElementById('upc2').classList.toggle('sel',p==='mt5_langsung');
  document.getElementById('upc2').classList.toggle('p2',p==='mt5_langsung');
}

function onFiles(f){
  var incoming=Array.from(f);
  var skipped=0;
  incoming.forEach(function(file){
    var exists=selFiles.some(function(old){
      return old.name===file.name&&old.size===file.size&&old.lastModified===file.lastModified;
    });
    if(exists){skipped++;return;}
    if(selFiles.length<5){selFiles.push(file);}
    else{skipped++;}
  });
  renderFL();
  if(skipped&&selFiles.length>=5){
    var sw=document.getElementById('swrn');
    if(sw){
      document.getElementById('ures').style.display='block';
      sw.style.display='block';
      sw.innerHTML='<b>Peringatan Upload:</b><br>Maksimal 5 file. File tambahan tidak dimasukkan ke daftar unggahan.';
    }
  }
  var input=document.getElementById('fi');
  if(input)input.value='';
}

function renderFL(){
  var el=document.getElementById('fl2');
  if(!selFiles.length){el.innerHTML='';return;}
  el.innerHTML=selFiles.map(function(f,i){
    return '<div class="fch"><span>📄 '+esc(f.name)+' <span style="color:var(--t3)">('+
      (f.size/1024).toFixed(1)+' KB)</span></span>'+
      '<span class="frm" onclick="rmF('+i+')">✕</span></div>';
  }).join('');
}

function rmF(i){selFiles.splice(i,1);renderFL();}

function esc(t){
  return String(t).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function stC(s){return {Relevan:'var(--green)',Direvisi:'var(--yellow)',TidakRelevan:'var(--red)'}[s]||'var(--blue)';}
function stK(s){return {Relevan:'D',Direvisi:'R',TidakRelevan:'X'}[s]||'X';}
function ico(s){return {Relevan:'✅',Direvisi:'⚠️',TidakRelevan:'❌'}[s]||'';}

function setLoad(bId,sId,tId,on,lbl){
  var b=document.getElementById(bId);if(b)b.disabled=on;
  var s=document.getElementById(sId);if(s)s.style.display=on?'block':'none';
  var t=document.getElementById(tId);if(t&&lbl)t.textContent=lbl;
  document.getElementById('lb').classList.toggle('on',on);
}

document.addEventListener('DOMContentLoaded',function(){
  upKelas('kelas','mapel');
  upKelas('uKelas','uMapel');
  upKelas('cKelas','cMapel');
  document.getElementById('btnE').addEventListener('click',runEval);
  document.getElementById('btnU').addEventListener('click',runUpload);
  document.getElementById('btnC').addEventListener('click',runCompare);
  var uz=document.getElementById('uz');
  uz.addEventListener('dragover',function(e){e.preventDefault();uz.classList.add('dv');});
  uz.addEventListener('dragleave',function(){uz.classList.remove('dv');});
  uz.addEventListener('drop',function(e){e.preventDefault();uz.classList.remove('dv');onFiles(e.dataTransfer.files);});
});

// ── EVALUASI MANUAL ──────────────────────────────────────────────────────────
async function runEval(){
  var soal=document.getElementById('soal').value.trim();
  var jawaban=document.getElementById('jawaban').value.trim();
  var mapel=document.getElementById('mapel').value;
  var kelas=parseInt(document.getElementById('kelas').value,10);
  if(!soal||!jawaban){alert('⚠️ Isi soal dan jawaban!');return;}
  setLoad('btnE','spE','txE',true,curP==='mt5_langsung'?'⏳ mT5 mengevaluasi...':'⏳ SBERT+mT5 memproses...');
  document.getElementById('res').style.display='block';
  document.getElementById('rcrd').style.display='none';
  try{
    var r=await fetch(API+'/api/evaluate',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({mapel:mapel,kelas:kelas,soal:soal,jawaban:jawaban,pendekatan:curP})
    });
    var d=await r.json();
    if(!r.ok)throw new Error(d.detail||'Gagal.');
    showResult(d,soal,jawaban,mapel);
  }catch(e){
    document.getElementById('ab').textContent='❌ '+e.message;
    document.getElementById('cl').innerHTML='<div style="font-size:.77rem;color:var(--t3)">⚠️ Cek backend localhost:8000</div>';
    document.getElementById('sbdg').style.display='none';
    document.getElementById('smets').style.display='none';
  }finally{
    setLoad('btnE','spE','txE',false,curP==='mt5_langsung'?'✨ Jalankan (mT5 Langsung)':'🔍 Jalankan Evaluasi Soal');
  }
}

function showResult(d,soal,jawaban,mapel){
  if(d.multi_result&&d.items){showMulti(d,soal,jawaban,mapel);return;}
  var score=Number(d.cosine_similarity||0);
  var status=d.status||(score>=THR?'Relevan':score>=0.70?'Direvisi':'Tidak Relevan');
  var pend=d.pendekatan||'SBERT+mT5';
  var pb=document.getElementById('pbadge');
  pb.textContent=pend;
  pb.style.background=pend.indexOf('mT5 Langsung')>=0?'var(--pl)':'var(--bl)';
  pb.style.color=pend.indexOf('mT5 Langsung')>=0?'var(--purple)':'var(--bd)';
  var circ=232.48;
  var c=document.getElementById('sc');
  c.style.strokeDashoffset=circ*(1-Math.min(1,score));
  c.style.stroke=stC(status);
  document.getElementById('sd').textContent=Math.round(score*100)+'%';
  document.getElementById('sdesc').textContent='Nilai: '+score.toFixed(4)+' | '+pend;
  var b=document.getElementById('sbdg');
  b.textContent=ico(status)+' '+status;
  b.className='sbg '+stK(status);
  b.style.display='inline-flex';
  document.getElementById('smets').style.display='grid';
  document.getElementById('qs').textContent=(Number(d.question_similarity||0)*100).toFixed(1)+'%';
  document.getElementById('as').textContent=(Number(d.answer_similarity||0)*100).toFixed(1)+'%';
  var rg=d.rouge1||{};
  if(rg.f!==undefined){
    document.getElementById('rm').style.display='flex';
    document.getElementById('rs').textContent=(rg.f*100).toFixed(1)+'%';
  }
  var ch=d.top_chunks||[];
  if(ch.length){
    document.getElementById('cl').innerHTML=ch.map(function(c,i){
      return '<div class="ci"><div class="cih"><span class="cin">📄 #'+(i+1)+'</span>'+
        '<span class="cis">sim='+Number(c.score).toFixed(4)+'</span></div>'+
        '<div class="cit">'+esc(c.text||'')+'</div>'+
        (c.answer?'<div style="margin-top:.22rem;font-size:.68rem;color:var(--teal)">💡 Acuan: '+esc(c.answer)+'</div>':'')+
        '</div>';
    }).join('');
  }else{
    document.getElementById('cl').innerHTML='<div style="font-size:.77rem;color:var(--t3)">Tidak ada chunk.</div>';
  }
  document.getElementById('ab').textContent=d.analysis||'—';
  if(d.needs_recommendation&&d.recommendation){
    document.getElementById('rcrd').style.display='block';
    document.getElementById('rcbx').textContent=d.recommendation;
  }else{
    document.getElementById('rcrd').style.display='none';
  }
  addH({soal:soal,jawaban:jawaban,score:score,status:status,mapel:mapel,pend:pend,
    chunks:d.top_chunks||[],analysis:d.analysis||'',recommendation:d.recommendation||'',
    rouge1:d.rouge1||{},time:new Date().toLocaleTimeString('id-ID')});
}

function showMulti(d,soal,jawaban,mapel){
  var items=d.items||[];
  var valid=items.filter(function(i){return i.cosine_similarity!==undefined;});
  var avg=valid.length?valid.reduce(function(s,i){return s+Number(i.cosine_similarity||0);},0)/valid.length:0;
  var avgSt=avg>=THR?'Relevan':avg>=0.70?'Direvisi':'Tidak Relevan';
  var circ=232.48;
  document.getElementById('sc').style.strokeDashoffset=circ*(1-Math.min(1,avg));
  document.getElementById('sc').style.stroke=stC(avgSt);
  document.getElementById('sd').textContent=Math.round(avg*100)+'%';
  document.getElementById('sdesc').textContent=d.total+' soal | Rata-rata: '+(avg*100).toFixed(1)+'% | '+d.pendekatan;
  document.getElementById('pbadge').textContent=d.pendekatan||'';
  var b=document.getElementById('sbdg');
  b.textContent=ico(avgSt)+' '+avgSt+' ('+d.total+' soal)';
  b.className='sbg '+stK(avgSt);b.style.display='inline-flex';
  document.getElementById('smets').style.display='none';
  var clrMap={Relevan:'var(--blue)',Direvisi:'var(--orange)',TidakRelevan:'var(--red)',Error:'var(--red)'};
  document.getElementById('cl').innerHTML=items.map(function(it){
    var sc=Number(it.cosine_similarity||0);
    var st=it.status||'Error';
    var clr=clrMap[st]||'var(--red)';
    var html='<div class="ci" style="border-left-color:'+clr+'">';
    html+='<div class="cih"><span class="cin">📝 Soal #'+it.nomor+'</span>';
    html+='<span class="cis" style="color:'+clr+'">'+ico(st)+' '+st+' — '+(sc*100).toFixed(1)+'%</span></div>';
    html+='<div class="cit" style="font-weight:700">'+esc(it.soal_input||'')+'</div>';
    html+='<div class="cit" style="color:var(--t3)">Jawaban: '+esc(it.jawaban_input||'')+'</div>';
    if(it.reference_answer)html+='<div style="font-size:.68rem;color:var(--teal);margin-top:.2rem">💡 Acuan: '+esc(it.reference_answer)+'</div>';
    var topCh=(it.top_chunks||[]).slice(0,1);
    if(topCh.length)html+='<div style="font-size:.67rem;color:var(--t3);margin-top:.18rem;line-height:1.55">📚 '+esc((topCh[0].text||'').slice(0,420))+'</div>';
    if(it.recommendation)html+='<div style="font-size:.7rem;color:var(--purple);margin-top:.22rem">✨ '+esc(it.recommendation.slice(0,180))+'</div>';
    html+='</div>';
    return html;
  }).join('');
  var dr=items.filter(function(i){return i.status==='Relevan';}).length;
  var rv=items.filter(function(i){return i.status==='Direvisi';}).length;
  var dk=items.filter(function(i){return i.status==='TidakRelevan';}).length;
  document.getElementById('ab').textContent=d.total+' soal dievaluasi.\n✅ Relevan: '+dr+'  ⚠️ Direvisi: '+rv+'  ❌ TidakRelevan: '+dk;
  document.getElementById('rcrd').style.display='none';
  items.forEach(function(it){
    if(it.cosine_similarity!==undefined){
      addH({soal:it.soal_input,jawaban:it.jawaban_input,score:Number(it.cosine_similarity||0),
        status:it.status,mapel:mapel,pend:d.pendekatan,chunks:it.top_chunks||[],
        analysis:it.analysis||'',recommendation:it.recommendation||'',
        rouge1:it.rouge1||{},time:new Date().toLocaleTimeString('id-ID')});
    }
  });
}

function addH(e){hist.unshift(e);hist=hist.slice(0,50);renderH();}

// ── UPLOAD ────────────────────────────────────────────────────────────────────
async function runUpload(){
  if(!selFiles.length){alert('⚠️ Pilih minimal 1 file!');return;}
  var mapel=document.getElementById('uMapel').value;
  var kelas=document.getElementById('uKelas').value;
  setLoad('btnU','spU','txU',true,'⏳ Mengevaluasi file...');
  document.getElementById('ures').style.display='none';
  var fd=new FormData();
  selFiles.forEach(function(f){fd.append('files',f,f.name);});
  fd.append('mapel',mapel);fd.append('kelas',kelas);fd.append('pendekatan',curUP);
  try{
    var r=await fetch(API+'/api/evaluate-files',{method:'POST',body:fd});
    var d=await r.json();
    if(!r.ok)throw new Error(d.detail||'Gagal.');
    lastUpload=d;showUpload(d);
  }catch(e){alert('❌ '+e.message);}
  finally{setLoad('btnU','spU','txU',false,'📂 Evaluasi File');}
}

function showUpload(d){
  document.getElementById('ures').style.display='block';
  var s=d.summary||{};
  document.getElementById('usum').innerHTML=
    '<div class="sch"><div class="sn">'+(s.total_item||0)+'</div><div class="sk">Total</div></div>'+
    '<div class="sch" style="border-color:#86efac"><div class="sn" style="color:var(--green)">'+(s.Relevan||0)+'</div><div class="sk">Relevan</div></div>'+
    '<div class="sch" style="border-color:var(--yellow)"><div class="sn" style="color:var(--yd)">'+(s.direvisi||0)+'</div><div class="sk">Direvisi</div></div>'+
    '<div class="sch" style="border-color:#fca5a5"><div class="sn" style="color:var(--red)">'+(s.TidakRelevan||0)+'</div><div class="sk">TidakRelevan</div></div>';
  var skip=d.skipped_files||[];
  var sw=document.getElementById('swrn');
  if(skip.length){
    sw.style.display='block';
    sw.innerHTML='⚠️ '+skip.length+' file: '+skip.map(function(f){return '<b>'+esc(f.file)+'</b> ('+esc(f.reason)+')';}).join(', ');
  }else{sw.style.display='none';}
  var rows=d.items||[];
  var clrMap={Relevan:'#15803d',Direvisi:'#92400e',TidakRelevan:'#b91c1c'};
  if(rows.length){
    document.getElementById('utb').innerHTML=rows.map(function(r){
      return '<tr><td>'+r.nomor+'</td>'+
        '<td style="font-size:.67rem;color:var(--t3);max-width:90px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+esc(r.source_file||'-')+'</td>'+
        '<td style="max-width:155px;white-space:normal;font-size:.74rem">'+esc((r.soal||'').slice(0,70))+'</td>'+
        '<td style="font-size:.72rem">'+esc((r.jawaban_guru||'').slice(0,40))+'</td>'+
        '<td style="font-size:.69rem;color:var(--t3)">'+esc((r.jawaban_acuan||'').slice(0,40))+'</td>'+
        '<td style="font-weight:700;color:var(--blue);font-family:\'Fredoka One\',sans-serif">'+(Number(r.skor_akhir||0)*100).toFixed(1)+'%</td>'+
        '<td style="font-size:.7rem">'+(Number(r.skor_pertanyaan||0)*100).toFixed(1)+'%</td>'+
        '<td style="font-size:.7rem">'+(Number(r.skor_jawaban||0)*100).toFixed(1)+'%</td>'+
        '<td><span style="font-weight:800;color:'+(clrMap[r.status]||'#666')+'">'+ico(r.status)+' '+r.status+'</span></td></tr>';
    }).join('');
  }else{
    document.getElementById('utb').innerHTML='<tr><td colspan="9" style="text-align:center;color:var(--t3);padding:1.5rem;">Tidak ada data.</td></tr>';
  }
}

function dlUploadCSV(){
  if(!lastUpload||!lastUpload.items){alert('Belum ada data.');return;}
  var hdr=['No','File','Mapel','Kelas','Soal','Jawaban Guru','Jawaban Acuan BSE',
    'Skor Akhir','Skor Pertanyaan','Skor Jawaban','ROUGE1_F','Status','Analisis','Rekomendasi mT5',
    'Chunk1_Teks','Chunk1_Skor','Chunk1_Referensi',
    'Chunk2_Teks','Chunk2_Skor','Chunk2_Referensi',
    'Chunk3_Teks','Chunk3_Skor','Chunk3_Referensi'];
  var rows=lastUpload.items.map(function(r){
    var c=r.top_chunks||[];var c1=c[0]||{},c2=c[1]||{},c3=c[2]||{};
    return [r.nomor,r.source_file||'',r.mapel||'',r.kelas||'',
      r.soal||'',r.jawaban_guru||'',r.jawaban_acuan||'',
      (r.skor_akhir||0).toFixed(4),(r.skor_pertanyaan||0).toFixed(4),(r.skor_jawaban||0).toFixed(4),
      (r.rouge1_f||0).toFixed(4),r.status||'',r.analisis||'',r.rekomendasi||'',
      c1.text||'',(c1.score||0).toFixed(4),c1.reference||c1.answer||'',
      c2.text||'',(c2.score||0).toFixed(4),c2.reference||c2.answer||'',
      c3.text||'',(c3.score||0).toFixed(4),c3.reference||c3.answer||''
    ].map(function(v){return '"'+String(v).replace(/"/g,'""')+'"';}).join(',');
  });
  dlCSV([hdr.join(',')].concat(rows).join('\n'),'hasil_upload_evaluasi.csv');
}

// ── PERBANDINGAN ──────────────────────────────────────────────────────────────
async function runCompare(){
  var soal=document.getElementById('cSoal').value.trim();
  var jawaban=document.getElementById('cJawaban').value.trim();
  var mapel=document.getElementById('cMapel').value;
  var kelas=parseInt(document.getElementById('cKelas').value,10);
  if(!soal||!jawaban){alert('⚠️ Isi soal dan jawaban!');return;}
  setLoad('btnC','spC','txC',true,'⏳ Menjalankan kedua pendekatan...');
  document.getElementById('cres').style.display='none';
  try{
    var r=await fetch(API+'/api/evaluate-both',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({mapel:mapel,kelas:kelas,soal:soal,jawaban:jawaban})
    });
    var d=await r.json();
    if(!r.ok)throw new Error(d.detail||'Gagal.');
    showCompare(d);
  }catch(e){alert('❌ '+e.message);}
  finally{setLoad('btnC','spC','txC',false,'⚖️ Bandingkan Kedua Pendekatan');}
}

function renderCol(res){
  var score=Number(res.cosine_similarity||0);
  var status=normS(res.status||'Tidak Relevan');
  var rg=res.rouge1||{};
  var ansRg=res.rouge1_answer||{};
  var det=res.answer_match_details||{};
  var th=res.thresholds||{};
  var clrM={Relevan:'#15803d',Direvisi:'#92400e','Tidak Relevan':'#b91c1c'};
  var h='<div class="cmet"><span class="cml">Skor Akhir</span><span class="cmv" style="color:var(--blue)">'+(score*100).toFixed(1)+'%</span></div>'+
    '<div class="cmet"><span class="cml">Status</span><span class="cmv" style="color:'+(clrM[status]||'#666')+'">'+ico(status)+' '+status+'</span></div>'+
    '<div class="cmet"><span class="cml">Ringkasan</span><span class="cmv">'+statusScoreText(score,status)+'</span></div>'+
    '<div class="cmet"><span class="cml">Skor Pertanyaan</span><span class="cmv">'+(Number(res.question_similarity||0)*100).toFixed(1)+'%</span></div>'+
    '<div class="cmet"><span class="cml">Skor Jawaban</span><span class="cmv">'+(Number(res.answer_similarity||0)*100).toFixed(1)+'%</span></div>';
  if(rg.f!==undefined){
    h+='<div class="cmet"><span class="cml">ROUGE-1 F</span><span class="cmv">'+(rg.f*100).toFixed(1)+'%</span></div>'+
      '<div class="cmet"><span class="cml">ROUGE-1 Recall</span><span class="cmv">'+(rg.recall*100).toFixed(1)+'%</span></div>'+
      '<div class="cmet"><span class="cml">ROUGE-1 Precision</span><span class="cmv">'+(rg.precision*100).toFixed(1)+'%</span></div>';
  }
  if(ansRg.f!==undefined){
    h+='<div class="cmet"><span class="cml">ROUGE Jawaban-Acuan</span><span class="cmv">'+(Number(ansRg.f||0)*100).toFixed(1)+'%</span></div>';
  }
  h+='<div style="margin-top:.75rem;font-size:.73rem;line-height:1.65;color:var(--t2);background:var(--bg);border:1px solid var(--bg2);border-radius:10px;padding:.6rem">'+
    '<b>Detail Perhitungan:</b><br>'+
    'Pendekatan: '+esc(res.pendekatan||'-')+'<br>'+
    (det.exact!==undefined?'Exact match jawaban: '+(Number(det.exact||0)*100).toFixed(1)+'%<br>':'')+
    (det.overlap!==undefined?'Overlap kata: '+(Number(det.overlap||0)*100).toFixed(1)+'%<br>':'')+
    (det.sem_ref!==undefined?'Semantik jawaban-acuan: '+(Number(det.sem_ref||0)*100).toFixed(1)+'%<br>':'')+
    (det.rouge1_f!==undefined?'ROUGE mT5: '+(Number(det.rouge1_f||0)*100).toFixed(1)+'%<br>':'')+
    (th.accepted!==undefined?'Threshold relevan: '+(Number(th.accepted||0)*100).toFixed(0)+'%, revisi: '+(Number(th.revised||0)*100).toFixed(0)+'%':'')+
    (th.rouge_accept!==undefined?'Threshold ROUGE relevan: '+(Number(th.rouge_accept||0)*100).toFixed(0)+'%, revisi: '+(Number(th.rouge_revise||0)*100).toFixed(0)+'%':'')+
    '</div>';
  if(res.recommendation){
    h+='<div style="margin-top:.75rem;font-size:.72rem;line-height:1.6;color:var(--t2);background:var(--bg);border-radius:8px;padding:.55rem;white-space:pre-wrap">'+esc(res.recommendation.slice(0,350))+'</div>';
  }
  return h;
}

function showCompare(d){
  document.getElementById('cres').style.display='block';
  document.getElementById('cp1b').innerHTML=renderCol(d.sbert_mt5||{});
  document.getElementById('cp2b').innerHTML=renderCol(d.mt5_langsung||{});
  var p=d.perbandingan||{};
  document.getElementById('cvrd').innerHTML='<b>📋 Kesimpulan:</b> '+esc(p.kesimpulan||'')+
    ' Selisih skor: <b>'+((p.selisih_skor||0)*100).toFixed(2)+'%</b>.'+
    ' Pendekatan 1 pakai cosine similarity; Pendekatan 2 pakai ROUGE-1.';
}

// ── RIWAYAT ───────────────────────────────────────────────────────────────────
function renderH(){
  var tb=document.getElementById('hb');
  if(!hist.length){
    tb.innerHTML='<tr><td colspan="7" style="text-align:center;color:var(--t3);padding:1.5rem;">📭 Belum ada riwayat.</td></tr>';
    return;
  }
  var clrM={Relevan:'#15803d',Direvisi:'#92400e',TidakRelevan:'#b91c1c'};
  tb.innerHTML=hist.map(function(h,i){
    return '<tr>'+
      '<td style="color:var(--t3)">'+(i+1)+'</td>'+
      '<td style="max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">'+esc(h.soal||'')+'</td>'+
      '<td style="font-weight:700;color:var(--blue);font-family:\'Fredoka One\',sans-serif">'+(Number(h.score||0)*100).toFixed(1)+'%</td>'+
      '<td><span style="font-weight:800;color:'+(clrM[h.status]||'#666')+'">'+ico(h.status)+' '+h.status+'</span></td>'+
      '<td style="color:var(--t3)">'+(h.mapel||'')+'</td>'+
      '<td style="font-size:.7rem;color:var(--t3)">'+esc(h.pend||'')+'</td>'+
      '<td style="font-size:.7rem;color:var(--t3)">'+(h.time||'')+'</td>'+
      '</tr>';
  }).join('');
}

function clrH(){hist=[];renderH();}

function dlRiwayatCSV(){
  if(!hist.length){alert('Belum ada riwayat.');return;}
  var hdr=['No','Soal','Jawaban','Skor Akhir','Status','Mapel','Pendekatan','Waktu',
    'Analisis','Rekomendasi mT5 (Saran Perbaikan)',
    'ROUGE1_F','ROUGE1_Recall','ROUGE1_Precision',
    'Chunk1_Teks','Chunk1_Skor','Chunk1_Jawaban_Acuan','Chunk1_Referensi_Buku',
    'Chunk2_Teks','Chunk2_Skor','Chunk2_Jawaban_Acuan','Chunk2_Referensi_Buku',
    'Chunk3_Teks','Chunk3_Skor','Chunk3_Jawaban_Acuan','Chunk3_Referensi_Buku'];
  var rows=hist.map(function(h,i){
    var ch=h.chunks||[];var c1=ch[0]||{},c2=ch[1]||{},c3=ch[2]||{};var r1=h.rouge1||{};
    return [i+1,h.soal||'',h.jawaban||'',Number(h.score||0).toFixed(4),
      h.status||'',h.mapel||'',h.pend||'',h.time||'',
      h.analysis||'',h.recommendation||'',
      (r1.f||0).toFixed(4),(r1.recall||0).toFixed(4),(r1.precision||0).toFixed(4),
      c1.text||'',(c1.score||0).toFixed(4),c1.answer||'',c1.reference||'',
      c2.text||'',(c2.score||0).toFixed(4),c2.answer||'',c2.reference||'',
      c3.text||'',(c3.score||0).toFixed(4),c3.answer||'',c3.reference||''
    ].map(function(v){return '"'+String(v).replace(/"/g,'""')+'"';}).join(',');
  });
  dlCSV([hdr.join(',')].concat(rows).join('\n'),'riwayat_evaluasi_soal.csv');
}

function dlCSV(csv,fname){
  var blob=new Blob(['\uFEFF'+csv],{type:'text/csv;charset=utf-8;'});
  var a=document.createElement('a');
  a.href=URL.createObjectURL(blob);
  a.download=fname;a.click();
}
