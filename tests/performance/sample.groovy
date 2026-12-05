import groovy.json.JsonOutput
import groovy.json.JsonSlurper

final String base = 'http://127.0.0.1:18081'
final String token = vars.get('token')
final int pollMs = props.getProperty('pollMs', '2000').toInteger()
final int analysisLimitMs = props.getProperty('analysisLimitMs', '600000').toInteger()

def insist = { boolean condition, String reason ->
    if (!condition) throw new IllegalStateException(reason)
}
def request = { String method, String path, int expectedCode, Map json = null ->
    HttpURLConnection connection = URI.create(base + path).toURL().openConnection() as HttpURLConnection
    try {
        connection.instanceFollowRedirects = false
        connection.requestMethod = method
        connection.connectTimeout = 15000
        connection.readTimeout = 185000
        connection.setRequestProperty('Authorization', 'Bearer ' + token)
        if (json != null) {
            connection.doOutput = true
            connection.setRequestProperty('Content-Type', 'application/json')
            byte[] body = JsonOutput.toJson(json).getBytes('UTF-8')
            connection.setFixedLengthStreamingMode(body.length)
            connection.outputStream.withCloseable { it.write(body) }
        }
        int actualCode = connection.responseCode
        SampleResult.setResponseCode(String.valueOf(actualCode))
        if (actualCode != expectedCode) {
            connection.errorStream?.close()
            throw new IllegalStateException(method + ' returned HTTP ' + actualCode + ' (expected ' + expectedCode + ')')
        }
        connection.inputStream.withCloseable { new JsonSlurper().parse(it) }
    } finally {
        connection.disconnect()
    }
}

try {
    insist(token != null && !token.isBlank(), 'Missing test credential')
    if (Parameters == 'PERF01') {
        String profile = vars.get('profile_id')
        insist(profile ==~ /[0-9a-f-]{36}/, 'Invalid profile fixture')
        String path = '/api/v1/application-profiles/' + profile + '/analysis'
        long deadline = System.nanoTime() + analysisLimitMs * 1_000_000L
        def queued = request('POST', path + '?forceRefresh=true', 202)
        insist(queued.job_id instanceof String && queued.job_id ==~ /[0-9a-f-]{36}/, 'Invalid job identifier')
        def job
        while (true) {
            job = request('GET', path + '/' + queued.job_id, 200)
            if (job.status == 'SUCCEEDED') break
            insist(job.status in ['RUNNING', 'PENDING'], 'Analysis terminal status ' + job.status)
            if (System.nanoTime() >= deadline) {
                SampleResult.setResponseCode('TIMEOUT')
                throw new IllegalStateException('Analysis polling deadline exceeded')
            }
            Thread.sleep(pollMs)
        }
        insist(job.result?.analysis_id == profile, 'Analysis belongs to another profile')
        def report = job.result?.report
        insist(report?.degraded == false, 'Analysis is degraded')
        def score = report?.matching_score
        insist(score instanceof Number && score >= 0 && score <= 1, 'Missing or invalid matching score')
        def sql = job.result?.skills?.find { it.jd_skill_id?.equalsIgnoreCase('sql') || it.jd_skill_name?.equalsIgnoreCase('sql') }
        insist(sql?.semantic_alignment == 'MISSING', 'Expected SQL gap was not reported')
    } else {
        insist(Parameters == 'PERF02', 'Unknown test plan')
        String session = vars.get('session_id')
        insist(session ==~ /[0-9a-f-]{36}/, 'Invalid interview fixture')
        def result = request('POST', '/api/v2/sessions/' + session + '/interview/next-question', 200, [
            request_id: UUID.randomUUID().toString(),
            expected_state_version: vars.get('state_version').toInteger(),
        ])
        insist(result.session_id == session && result.conversation?.phase == 'INTERVIEW' && result.is_finished == false,
            'Unexpected interview session or phase')
        def turn = result.pending_turn
        insist(turn?.turn_id instanceof String && turn.mode == 'CODING' && turn.question instanceof String &&
            (turn.question =~ /(?i)\bSQL\b|truy vấn|\bquery\b/).find(), 'Missing SQL coding question')
        insist((turn.coding_spec?.language ?: turn.coding_language) == 'sql', 'Question coding language is not SQL')
        def objective = result.report?.objectives?.find { it.objective_id == turn.objective_id }
        insist(objective?.skill_id == 'sql', 'Question objective does not target SQL')
        final String sqlSource = 'The developer must write SQL queries that use joins and aggregations for operational reporting.'
        insist(objective?.jd_evidence_spans?.any { it.trim().equalsIgnoreCase(sqlSource) } == true,
            'Question objective is missing the SQL requirement from the test JD')
    }
    SampleResult.setResponseCode('200')
    SampleResult.setResponseMessage('OK')
    SampleResult.setSuccessful(true)
} catch (Exception failure) {
    if (SampleResult.getResponseCode() in ['', '200', '202']) SampleResult.setResponseCode('FAILED')
    SampleResult.setResponseMessage((failure.message ?: failure.class.simpleName).replaceAll(/[\r\n]+/, ' '))
    SampleResult.setSuccessful(false)
}

