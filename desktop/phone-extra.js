(function(){
  if(window.__nqCtx||!window.NQDesk) return; window.__nqCtx=1;
  const IC={paste:'<svg viewBox="0 0 24 24"><rect x="8" y="3" width="8" height="4" rx="1"/><path d="M16 5h2a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h2"/></svg>',
    copy:'<svg viewBox="0 0 24 24"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h8"/></svg>',
    clear:'<svg viewBox="0 0 24 24"><path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/></svg>'};
  function close(){const m=document.getElementById('nqCtx'); if(m) m.remove();}
  async function clip(){ try{ if(window.NQDesk&&NQDesk.clip) return NQDesk.clip(); return await navigator.clipboard.readText(); }catch(e){return ""} }
  document.addEventListener('contextmenu',e=>{
    const d=e.target.closest&&e.target.closest('#scrDial .display'); if(!d||e.target.closest('.pastebtn')) return;
    e.preventDefault(); close();
    const has=!!document.getElementById('dialNum').textContent.trim();
    const m=document.createElement('div'); m.id='nqCtx';
    m.innerHTML=`<button data-a="paste">${IC.paste}لصق<kbd>Ctrl+V</kbd></button>`+(has?`<button data-a="copy">${IC.copy}نسخ الرقم</button><button data-a="clear">${IC.clear}مسح</button>`:'');
    document.body.appendChild(m);
    const w=m.offsetWidth,h=m.offsetHeight; m.style.left=Math.min(e.clientX,innerWidth-w-8)+'px'; m.style.top=Math.min(e.clientY,innerHeight-h-8)+'px';
    m.onclick=async ev=>{const a=ev.target.closest('button'); if(!a) return; const k=a.dataset.a; close();
      if(k==='paste'){ const t=await clip(); if(t) dialSet(t); else toast('مفيش رقم منسوخ'); }
      if(k==='copy'){ try{ navigator.clipboard.writeText(document.getElementById('dialNum').textContent.trim()); toast('اتنسخ'); }catch(_){} }
      if(k==='clear'){ document.getElementById('dialNum').textContent=''; } };
  });
  addEventListener('mousedown',e=>{ if(!e.target.closest('#nqCtx')) close(); }); addEventListener('blur',()=>{if(!window.__keepCtx)close()}); addEventListener('keydown',e=>{ if(e.key==='Escape') close(); });
})();
/* نسخ الرقم: زرار جنب الرقم في شاشة المكالمة + كليك يمين على أي رقم في السجل */
(function(){
  if(window.__nqCopy||!window.NQDesk) return; window.__nqCopy=1;
  const copy=t=>{ t=String(t||'').replace(/[^\d+*#]/g,''); if(!t) return; try{ navigator.clipboard.writeText(t); toast('📋 اتنسخ '+t); }catch(e){} };
  const n=document.getElementById('cNum');
  if(n&&!document.getElementById('cNumCopy')){
    const b=document.createElement('button'); b.id='cNumCopy'; b.type='button'; b.title='نسخ الرقم'; b.setAttribute('aria-label','نسخ الرقم');
    b.style.cssText='margin-inline-start:8px;background:none;border:0;cursor:pointer;color:inherit;opacity:.7;vertical-align:middle;padding:4px;min-width:28px;min-height:28px';
    b.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h8"/></svg>';
    b.onclick=e=>{ e.stopPropagation(); copy(n.textContent); };
    n.insertAdjacentElement('afterend',b);
  }
  document.addEventListener('contextmenu',e=>{
    const row=e.target.closest&&e.target.closest('#logList > *, #scrLog .card > *'); if(!row) return;
    const m=(row.textContent||'').match(/\+?\d[\d\s]{5,}\d/); if(!m) return;
    e.preventDefault(); copy(m[0]);
  });
})();
