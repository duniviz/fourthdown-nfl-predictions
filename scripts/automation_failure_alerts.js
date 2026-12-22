/* Alert on main-branch production workflow failures only. */
'use strict';

function eligible(run, fullName) {
  return run && ['failure','timed_out'].includes(run.conclusion) &&
      run.head_branch === 'main' && run.head_repository?.full_name === fullName &&
      !['pull_request','pull_request_target'].includes(run.event) &&
      Number.isSafeInteger(run.id) && run.id > 0;
}

async function alert({github,context,core}) {
  const run=context.payload.workflow_run;
  const fullName=context.repo.owner+'/'+context.repo.repo;
  if(!eligible(run,fullName)) return;
  const title='[Automation] '+run.name+' failed';
  const marker='<!-- fourthdown-alert-run:'+run.id+' -->';
  // Search both open and closed matching issues so replayed events do not
  // recreate an issue a maintainer already handled. Different failed runs
  // still append to the existing open workflow issue.
  const issues=(await github.paginate(github.rest.issues.listForRepo,{
    ...context.repo,state:'all',per_page:100
  })).filter(i=>!i.pull_request&&i.title===title);
  for(const issue of issues) {
    if((issue.body||'').includes(marker)) return;
    const comments=await github.paginate(github.rest.issues.listComments,{
      ...context.repo,issue_number:issue.number,per_page:100
    });
    if(comments.some(c=>(c.body||'').includes(marker))) return;
  }

  // Preserve the already-existing count-prop retry policy only. Do not
  // expand it to daily DK, college, weekly evaluation, or research jobs.
  if(run.name==='Publish count prop projections'&&Number(run.run_attempt||1)===1) {
    try {
      const current=(await github.rest.actions.getWorkflowRun({...context.repo,run_id:run.id})).data;
      if(Number(current.run_attempt||1)>1 || current.status!=='completed') return;
      await github.rest.actions.reRunWorkflowFailedJobs({...context.repo,run_id:run.id});
      core.warning('Automatic one-time count-prop retry dispatched: '+run.html_url);
      return;
    } catch(err) {
      core.warning('Existing count-prop retry failed: '+err.message);
    }
  }
  const body=[
    'FOURTHDOWN pipeline needs attention.',
    '',
    '- Workflow: '+run.name,
    '- Conclusion: '+run.conclusion,
    '- Branch: '+run.head_branch,
    '- Commit: '+run.head_sha,
    '- Run: '+run.html_url,
    '- Attempt: '+(run.run_attempt||1),
    '- Count-prop recovery: one failed-job retry is automatic; other errors need review.',
    '',
    'No forecast, odds, capture window or model promotion was changed by this alert.',
    'Review the run logs before deciding how to recover. Missing provider quotes must not be fabricated.',
    '',
    marker
  ].join('\n');
  const current=issues.find(i=>i.state==='open');
  if(current) await github.rest.issues.createComment({...context.repo,issue_number:current.number,body});
  else await github.rest.issues.create({...context.repo,title,body});
}

module.exports={eligible,alert};
