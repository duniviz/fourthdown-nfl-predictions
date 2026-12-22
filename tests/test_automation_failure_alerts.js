const assert=require('node:assert/strict');
const {eligible,alert}=require('../scripts/automation_failure_alerts');
const fullName='duniviz/fourthdown-nfl-predictions';
const run={id:123,conclusion:'failure',head_branch:'main',head_repository:{full_name:fullName},
  event:'schedule',name:'College basketball projections',run_attempt:1,html_url:'https://github.com/example/actions/runs/123'};
function fixture(r=run,issues=[],comments={}) {
  const calls=[];
  const listForRepo=()=>{},listComments=()=>{};
  const github={
    paginate:async(method,params)=>method===listForRepo?issues:(comments[params.issue_number]||[]),
    rest:{
      issues:{listForRepo,listComments,create:async args=>calls.push(['create',args]),
        createComment:async args=>calls.push(['comment',args])},
      actions:{getWorkflowRun:async()=>({data:{status:'completed',run_attempt:1}}),
        reRunWorkflowFailedJobs:async args=>calls.push(['retry',args])}
    }
  };
  return {calls,github,context:{repo:{owner:'duniviz',repo:'fourthdown-nfl-predictions'},payload:{workflow_run:r}},core:{warning:()=>{}}};
}
async function main(){
  assert.equal(eligible(run,fullName),true);
  for(const bad of [{...run,event:'pull_request'},{...run,event:'pull_request_target'},
                    {...run,head_branch:'topic'},{...run,head_repository:{full_name:'fork/repo'}},
                    {...run,conclusion:'success'},{...run,conclusion:'skipped'}]){
    const f=fixture(bad);await alert(f);assert.deepEqual(f.calls,[]);
  }
  let f=fixture();await alert(f);assert.equal(f.calls[0][0],'create');
  const {title,body}=f.calls[0][1];
  assert.match(body,/fourthdown-alert-run:123/);
  f=fixture(run,[{title,body,number:42,state:'closed'}]);await alert(f);assert.deepEqual(f.calls,[]);
  f=fixture(run,[{title,body:'prior',number:42,state:'open'}],{42:[{body}]});await alert(f);assert.deepEqual(f.calls,[]);
  f=fixture({...run,id:124},[{title,body,number:42,state:'open'}]);await alert(f);assert.equal(f.calls[0][0],'comment');
  assert.match(f.calls[0][1].body,/fourthdown-alert-run:124/);
  f=fixture({...run,name:'Daily DraftKings player prop refresh'});await alert(f);assert.deepEqual(f.calls.map(c=>c[0]),['create']);
  f=fixture({...run,name:'Publish count prop projections'});await alert(f);assert.deepEqual(f.calls.map(c=>c[0]),['retry']);
  f=fixture({...run,name:'Publish count prop projections',run_attempt:2});await alert(f);assert.deepEqual(f.calls.map(c=>c[0]),['create']);
  console.log('Automation failure alerts: main-only, run dedupe, old count retry only verified');
}
main().catch(e=>{console.error(e);process.exitCode=1;});
