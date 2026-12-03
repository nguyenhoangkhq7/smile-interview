// Local Compose only. Credentials are supplied as JSON on stdin. Synthetic users are cleaned up.
import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';

const base = 'http://localhost:8081';
const front = 'http://localhost:3000';
const credentials = JSON.parse(readFileSync(0, 'utf8').trim());
const sandbox = process.env.HR_SMOKE_WORKDIR || process.cwd();
const random = randomUUID();
const accounts = [];
let checks = 0;

const q = value => "'" + String(value).replaceAll("'", "''") + "'";
const j = value => q(JSON.stringify(value)) + '::jsonb';
const id = value => q(value) + '::uuid';
function sql(statement) {
  const run = spawnSync('docker', ['compose','exec','-T','postgres','sh','-c',
    'exec psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'],
  { cwd:sandbox, input:statement, encoding:'utf8', timeout:25_000 });
  assert.equal(run.status, 0, run.stderr || String(run.error || 'psql failed'));
}

async function call(method, path, expected, token, body, host=base) {
  const headers = { 'content-type': 'application/json' };
  if (token) headers.authorization = 'Bearer ' + token;
  const response = await fetch(host + path, { method, headers,
    body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(20_000) });
  const text = await response.text();
  assert.equal(response.status, expected, method + ' ' + path + ' ' + (response.ok ? '' : text.slice(0, 350)));
  checks++;
  return text && response.headers.get('content-type')?.includes('json') ? JSON.parse(text) : undefined;
}

async function account(label) {
  const result = await call('POST','/api/auth/register',201,undefined,{
    username:'HR smoke ' + label, email:label + '-' + random + '@smoke.invalid',
    password:randomBytes(18).toString('hex'),
  });
  accounts.push(result.id);
  return result;
}

async function createDraft(token) {
  const form = new FormData();
  form.append('cvText', 'Curriculum Vitae\nProfessional Experience: Implemented a customer support API in Java.\nTechnical Skills: Java and SQL.\nProjects: Database reporting.');
  form.append('jdText', 'Job Description\nResponsibilities: Maintain Java services and write database queries.\nRequirements: Java and SQL.\nBenefits: Mentoring.');
  const response = await fetch(base + '/api/v1/application-profiles/drafts?roleTitle=Draft%20Test', {
    method: 'POST', headers: { authorization: 'Bearer ' + token }, body: form,
  });
  const result = await response.json();
  assert.equal(response.status, 200, JSON.stringify(result));
  checks++;
  return result.profileId;
}

function seed(owner, profile, legacy, interview) {
  const resume = randomUUID(), jd = randomUUID(), turn = randomUUID();
  const cvSkill = randomUUID(), sqlSkill = randomUUID(), gitSkill = randomUUID();
  const full = 'Implemented a LEFT JOIN from customers to orders and explained NULL values.';
  const jdText = 'Write SQL to retain customers without orders. Use Git for code review.';
  const state = {
    is_finished:true, turns:[{turn_id:'t1',objective_id:'o1'},{turn_id:'t2',objective_id:'o2'}],
    report:{objectives:[
      {objective_id:'o1',skill_id:'sql',assessment:'DEMONSTRATED_AT_TARGET',is_core:true},
      {objective_id:'o2',skill_id:'git',assessment:'DEMONSTRATED_BELOW_TARGET',is_core:false},
    ]},
  };
  sql(`BEGIN;
    INSERT INTO resumes(id,user_id,file_name,raw_text)
      VALUES (${id(resume)},${id(owner)},'hr-smoke-cv.txt',${q(full)});
    INSERT INTO job_descriptions(id,user_id,title,raw_text)
      VALUES (${id(jd)},${id(owner)},'hr-smoke-jd.txt',${q(jdText)});
    INSERT INTO application_profiles(id,resume_id,jd_id,title,role_title,status)
      VALUES (${id(profile)},${id(resume)},${id(jd)},'Shared test CV','Backend Test','ACTIVE');
    UPDATE application_profiles SET analysis_matching_score=0.36, analysis_degraded=false,
      analysis_analyzed_at=now(), analysis_runtime_revision=0
      ${legacy ? '' : ",analysis_scoring_method='WEIGHTED_COVERAGE',analysis_scoring_weight_total=1,analysis_scoring_weighted_coverage=0.36"}
      WHERE id=${id(profile)};
    INSERT INTO profile_cv_skills(id,application_profile_id,skill_code,skill_name)
      VALUES (${id(cvSkill)},${id(profile)},'sql','SQL JOIN');
    INSERT INTO profile_evidence_texts(id,cv_skill_id,kind,content)
      VALUES (${id(randomUUID())},${id(cvSkill)},'CV_SKILL',${q(full)});
    INSERT INTO profile_skills(id,application_profile_id,skill_code,skill_name,semantic_alignment,required_proficiency,importance_weight,priority,
        matched_cv_skill_id,estimated_proficiency,semantic_similarity,transfer_score,gap_magnitude,coverage_score,sort_order)
      VALUES (${id(sqlSkill)},${id(profile)},'sql','SQL JOIN','PARTIAL',4,0.8,0.352,
              ${id(cvSkill)},${legacy ? 'NULL,NULL,NULL,NULL,NULL' : '3,0.6,0.6,0.55,0.45'},0),
             (${id(gitSkill)},${id(profile)},'git','Git','MISSING',2,0.2,0.08,
              NULL,${legacy ? 'NULL,NULL,NULL,NULL,NULL' : '1,0,0,1,0'},1);
    INSERT INTO profile_evidence_texts(id,profile_skill_id,kind,content)
      VALUES (${id(randomUUID())},${id(sqlSkill)},'SKILL_JD','Write SQL to retain customers without orders.'),
             (${id(randomUUID())},${id(gitSkill)},'SKILL_JD','Use Git for code review.');
    ${legacy ? '' : `INSERT INTO interview_sessions(id,application_profile_id,attempt_number,status,ended_at,weighted_readiness_percent)
      VALUES (${id(interview)},${id(profile)},1,'COMPLETED',clock_timestamp(),67);
    SELECT store_interview_payloads(${id(interview)},NULL,${j(state)});
    INSERT INTO interview_turns(id,session_id,external_turn_id,turn_index,objective_code,question_text,answer_text)
      VALUES (${id(turn)},${id(interview)},'t1',1,'o1','Which JOIN retains every customer?',${q(full)});
    INSERT INTO interview_objective_assessments(id,session_id,skill_code,objective_code,assessment)
      VALUES (${id(randomUUID())},${id(interview)},'sql','o1','DEMONSTRATED_AT_TARGET');
    INSERT INTO interview_evidences(id,turn_id,criterion_code,observation,performance,response_excerpt,rationale)
      VALUES (${id(randomUUID())},${id(turn)},'sql-left-join','SUPPORTS','AT_TARGET',${q(full)},'Correct join and NULL semantics.');`}
    COMMIT;`);
}

const endpoint = '/api/v1/hr/cases';
const sharing = profile => '/api/v1/application-profiles/' + profile + '/hr-submission';
const approximately = (actual, expected) => assert(Math.abs(actual - expected) < 1e-8, actual + ' != ' + expected);

try {
  const hr = await call('POST','/api/auth/login',200,undefined,credentials);
  assert.equal(hr.role,'HR');
  const owner = await account('owner'), other = await account('other');
  const profile = randomUUID(), legacy = randomUUID(), interview = randomUUID();
  seed(owner.id, profile, false, interview);
  seed(owner.id, legacy, true);
  const detail = endpoint + '/' + profile;
  const criteria = detail + '/criteria';
  const ht = hr.token, ot = owner.token;
  const draft = await createDraft(ot);
  const draftCase = endpoint + '/' + draft;
  const job = randomUUID();
  const progress = async status => {
    const detail = await call('GET', draftCase, 200, ht);
    assert.equal(detail.item.analysis.status, status);
    return detail;
  };
  await progress('WAITING');
  assert((await call('GET',endpoint,200,ht)).items.some(item=>item.id===draft));
  await call('PUT',draftCase+'/findings',409,ht,{skillId:'sql',finding:'VERIFY'});
  await call('POST',draftCase+'/comparison',409,ht,{rules:[]});
  sql(`INSERT INTO skill_gap_jobs(id, application_profile_id, input_key, status, available_at)
    VALUES (${id(job)},${id(draft)},'hr-smoke-draft','PENDING',clock_timestamp()+interval '1 day');`);
  await progress('PENDING');
  sql(`UPDATE skill_gap_jobs SET status='RUNNING',phase_override=NULL,step='EXTRACT_SKILLS',
    claim_token=${id(randomUUID())},lease_until=clock_timestamp()+interval '1 day' WHERE id=${id(job)};`);
  assert.equal((await progress('RUNNING')).item.analysis.step, 'EXTRACT_SKILLS');
  sql(`UPDATE skill_gap_jobs SET status='FAILED',phase_override=NULL,step=NULL,claim_token=NULL,lease_until=NULL
    WHERE id=${id(job)};`);
  await progress('FAILED');
  sql(`BEGIN;
    UPDATE application_profiles SET analysis_matching_score=0.5, analysis_degraded=false,
      analysis_analyzed_at=COALESCE(analysis_analyzed_at, now()),analysis_runtime_revision=COALESCE(analysis_runtime_revision, 0)
      WHERE id=${id(draft)};
    UPDATE skill_gap_jobs SET status='SUCCEEDED' WHERE id=${id(job)};
    COMMIT;`);
  assert.equal((await progress('READY')).item.matchingScore,0.5);
  await call('DELETE','/api/v1/application-profiles/drafts/'+draft,204,ot);
  await call('GET',draftCase,404,ht);
  await call('GET',endpoint,401);
  await call('GET',endpoint,403,ot);
  await call('GET',endpoint + '?page=-1',400,ht);
  await call('GET',endpoint + '?filter=INVALID',400,ht);
  const reviewers = await call('GET','/api/v1/hr/reviewers',200,ht);
  assert(reviewers.some(item => item.id === hr.id));
  assert(!reviewers.some(item => item.id === owner.id));
  assert.equal((await call('GET',sharing(profile),200,ot)).shared,true);
  await call('PUT',sharing(profile),404,other.token,{shared:true});
  await call('PUT',sharing(profile),400,ot,{});
  assert.equal((await call('PUT',sharing(profile),200,ot,{shared:true})).shared,true);
  await call('PUT',sharing(profile),409,ot,{shared:false});
  const before = await call('GET',detail,200,ht);
  assert.equal(before.item.analysis.status,'READY');
  assert.equal(before.score.method,'WEIGHTED_COVERAGE');
  assert.equal(before.item.matchingScore,0.36);
  assert.match(before.documents.cvText,/LEFT JOIN/);
  assert.equal(before.interview.readiness,67);
  assert.deepEqual([before.interview.weightedMet,before.interview.weightedTotal],[2,3]);
  assert.equal(before.interview.evidence[0].performance,'AT_TARGET');
  assert.equal(before.skills.find(skill=>skill.id==='sql').estimated,3);
  assert.equal(before.skills.find(skill=>skill.id==='sql').cvExcerpts.length,1);
  assert((await call('GET',endpoint+'?filter=OPEN',200,ht)).items.some(item=>item.id===profile));
  await call('PUT',detail+'/assignment',422,ht,{reviewerId:owner.id});
  await call('PUT',detail+'/assignment',400,ht,{});
  assert.equal((await call('PUT',detail+'/assignment',200,ht,{reviewerId:hr.id})).item.assignee.id,hr.id);
  assert.equal((await call('PUT',detail+'/assignment',200,ht,{reviewerId:null})).item.assignee,null);
  await call('PUT',detail+'/findings',404,ht,{skillId:'unrelated',finding:'VERIFY'});
  await call('PUT',detail+'/findings',400,ht,{skillId:'sql',finding:'INVALID'});
  assert.equal((await call('PUT',detail+'/findings',200,ht,{skillId:'sql',finding:'VERIFY'})).skills.find(skill=>skill.id==='sql').finding,'VERIFY');
  await call('PUT',detail+'/decision',400,ht,{decision:'NEXT_ROUND',reason:' '});
  await call('PUT',detail+'/decision',403,ot,{decision:'NEXT_ROUND',reason:'Safe fixture'});
  const decided = await call('PUT',detail+'/decision',200,ht,{decision:'MORE_ASSESSMENT',reason:'Verify SQL.'});
  assert.equal(decided.decision.reason,'Verify SQL.');
  assert((await call('GET',endpoint+'?filter=DECIDED',200,ht)).items.some(item=>item.id===profile));
  const baseline = await call('GET',criteria,200,ht);
  assert.equal(baseline.revision,0);
  approximately(baseline.appliedCoverage,0.36);
  const rules = [{skillId:'sql',weight:0.9,required:5,whenMissing:'NONE'}];
  await call('POST',detail+'/comparison',422,ht,{rules:[...rules,...rules]});
  await call('POST',detail+'/comparison',400,ht,{rules:[{...rules[0],required:6}]});
  const preview = await call('POST',detail+'/comparison',200,ht,{rules});
  approximately(preview.draftCoverage,0.324/1.1);
  approximately(preview.skills.find(skill=>skill.id==='sql').draftGap,0.8);
  assert.equal(preview.skills.find(skill=>skill.id==='sql').draftVerify,true);
  assert.equal((await call('GET',criteria,200,ht)).draftRules.length,0);
  assert.equal((await call('PUT',criteria,200,ht,{revision:0,rules,apply:false})).revision,1);
  await call('PUT',criteria,409,ht,{revision:0,rules,apply:true});
  const applied = await call('PUT',criteria,200,ht,{revision:1,rules,apply:true});
  assert.equal(applied.appliedVersion,1);
  approximately(applied.appliedCoverage,preview.draftCoverage);
  const proxied = await call('GET','/api/hr/cases/'+profile,200,ht,undefined,front);
  assert.equal(proxied.decision.reason,'Verify SQL.');
  await call('GET','/api/hr/cases/'+profile,401,undefined,undefined,front);
  const older = await call('GET',endpoint+'/'+legacy,200,ht);
  assert.equal(older.score.method,'UNRECORDED');
  assert.equal(older.skills[0].estimated,null);
  assert.equal((await call('GET',endpoint+'/'+legacy+'/criteria',200,ht)).draftCoverage,null);
  await call('GET','/api/v2/interview/presets',200,ht);
  await call('PUT','/api/v2/interview/presets/not-a-preset',404,ht,{revision:0,config:{max_questions:6,duration_seconds:900}});
  await call('DELETE','/api/v1/application-profiles/'+profile,204,ot);
  await call('GET',detail,404,ht);
  await call('PUT',detail+'/assignment',404,ht,{reviewerId:hr.id});
  assert(!(await call('GET',endpoint+'?filter=DECIDED',200,ht)).items.some(item=>item.id===profile));
  await call('POST','/api/v1/application-profiles/'+profile+'/restore',204,ot);
  assert.equal((await call('GET',detail,200,ht)).decision.reason,'Verify SQL.');
  console.log('HR HTTP smoke passed: ' + checks + ' requests plus response, score, access and persistence assertions.');
} finally {
  if (accounts.length) sql('DELETE FROM users WHERE id IN (' + accounts.map(id).join(',') + ');');
}
