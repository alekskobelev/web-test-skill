pipeline {
    agent any

    parameters {
        booleanParam(
            name: 'BROWSER_SMOKE',
            defaultValue: false,
            description: 'Run optional real headless Chrome smoke check against a local fixture'
        )
    }

    environment {
        PYTHONDONTWRITEBYTECODE = '1'
    }

    stages {
        stage('Check (Tests, Root, EOL)') {
            steps {
                script {
                    if (isUnix()) {
                        sh 'python3 -B scripts/ci_check.py || python -B scripts/ci_check.py'
                    } else {
                        bat 'python -B scripts/ci_check.py'
                    }
                }
            }
        }

        stage('Browser Smoke (Optional)') {
            when {
                expression { return params.BROWSER_SMOKE }
            }
            steps {
                script {
                    if (isUnix()) {
                        sh '''
                            npm install -g @playwright/cli@0.1.27
                            playwright-cli install-browser chromium
                            python3 -B scripts/ci_check.py --skip-tests --browser-smoke
                        '''
                    } else {
                        bat '''
                            npm install -g @playwright/cli@0.1.27
                            python -B scripts/ci_check.py --skip-tests --browser-smoke
                        '''
                    }
                }
            }
        }
    }

    post {
        always {
            script {
                if (fileExists('web-test-runs')) {
                    junit allowEmptyResults: true, testResults: 'web-test-runs/**/report.junit.xml'
                    archiveArtifacts allowEmptyArchive: true, artifacts: 'web-test-runs/**/report.*, web-test-runs/**/evidence/**'
                }
            }
        }
    }
}
