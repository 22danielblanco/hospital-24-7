/* Each area keeps its forms mounted when switching between related tools. */
const areas = (() => {
  const parent = {activity:'command',scenarios:'incidents',mapping:'hl7',fhir:'hl7'};
  const images = ['admissions','doctor','nurse','supervisor','lab','pharmacy','interop','it','auditor'];
  const portrait = id => {
    const j=units.indexOf(id);
    if(j>=0)return `<i class="pportrait" aria-hidden="true" style="background-image:url(/static/equipo${j>=9?3:2}.png);background-size:300% 300%;background-position:${j%3*50}% ${Math.floor(j%9/3)*50}%"></i>`;
    const i=['welcome','capacity','porter','records'].indexOf(id);
    if(i>=0)return `<i class="pportrait" aria-hidden="true" style="background-image:url(/static/apoyo.png);background-size:200% 200%;background-position:${i%2*100}% ${Math.floor(i/2)*100}%"></i>`;
    const n=Math.max(0,images.indexOf(id));
    return `<i class="pportrait" aria-hidden="true" style="background-position:${n%4*100/3}% ${Math.floor(n/4)*50}%"></i>`;
  };
  function pane(view,key){
    const group=document.getElementById('view-'+view);
    const buttons=group.querySelectorAll('[data-pane]');
    if(!buttons.length)return;
    const target=[...buttons].find(b=>b.dataset.pane===key)||buttons[0];
    for(const b of buttons){
      const on=b===target;
      b.setAttribute('aria-pressed',String(on));
      document.getElementById(b.getAttribute('aria-controls')).hidden=!on;
    }
  }
  const clean=text=>text.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
  function filter(input){
    const list=document.getElementById(input.dataset.find);
    const query=clean(input.value);
    let count=0;
    for(const row of list.children){
      if(row.classList.contains('empty-state'))continue;
      row.hidden=!!query&&!clean(row.textContent+' '+(row.dataset.search||'')).includes(query);
      if(!row.hidden)count++;
    }
    input.nextElementSibling.textContent=query?(count?count+' coincidencias':'Sin coincidencias'):'';
  }
  const refresh=()=>document.querySelectorAll('[data-find]').forEach(input=>{if(input.value)filter(input)});
  function clear(list){
    const box=document.querySelector('[data-find="'+list+'"]');
    if(box){box.value='';filter(box)}
  }
  document.addEventListener('input',e=>{if(e.target.matches('[data-find]'))filter(e.target)});
  document.addEventListener('click',e=>{
    const b=e.target.closest('[data-pane],[data-trace-from],[data-profile-agent]');
    if(!b)return;
    if(b.dataset.pane){
      pane(state.activeView,b.dataset.pane);
    }else if(b.dataset.traceFrom){
      setView('mapping');
      $('mapping-message-select').value=b.dataset.traceFrom;
      traceSelectedMapping();
    }else if(b.dataset.profileAgent){
      if($('view-hospital').classList.contains('technical'))$('plegacy').click();
      setView('hospital');
      document.querySelector('#pactors [data-p="a:'+CSS.escape(b.dataset.profileAgent)+'"]')?.click();
    }
  });
  return {parent,portrait,pane,refresh,clear};
})();
