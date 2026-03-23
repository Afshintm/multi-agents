@Library("abcd-shared-jenkinslib") _

api = [
    type: "PYTHON_SERVER",
    app_name: "mlops-forms-api",
    namespace: "mlops",
    slack_channel: "rnd_mlops_deployments",
    helm_chart: "abcd-base-api",
    dockerfile: "services/api/Dockerfile",
    k8s_values_dir: "k8s_values/api",
    base_image: "python:3.12-slim",
    test_dir: "tests",
    env_definitions: [
        development: [
            deploy_to: [
                abcdau: [
                    helm_context: "abcd-staging-apse2"
                ],
            ],
        ],
        staging: [
            deploy_to: [
                abcdau: [
                    helm_context: "abcd-staging-apse2"
                ],
            ],
        ],
        production: [
            deploy_to: [
                abcdau: [
                    helm_context: "abcd-production-apse2"
                ],
            ],
        ]
    ]
]

ui = [
    type: "PYTHON_SERVER",
    app_name: "mlops-forms-ui",
    namespace: "mlops",
    slack_channel: "rnd_mlops_deployments",
    helm_chart: "abcd-base-api",
    skipSonarqube: true,
    dockerfile: "services/ui/Dockerfile",
    k8s_values_dir: "k8s_values/ui",
    base_image: "python:3.12-slim",
    test_dir: "tests",
    env_definitions: [
        development: [
            deploy_to: [
                abcdau: [
                    helm_context: "abcd-staging-apse2"
                ],
            ],
        ],
        staging: [
            deploy_to: [
                abcdau: [
                    helm_context: "abcd-staging-apse2"
                ],
            ],
        ],
        production: [
            deploy_to: [
                abcdau: [
                    helm_context: "abcd-production-apse2"
                ],
            ],
        ]
    ]
]

worker = [
    type: "PYTHON_SERVER",
    app_name: "mlops-forms-worker",
    namespace: "mlops",
    slack_channel: "rnd_mlops_deployments",
    helm_chart: "abcd-message-worker",
    skipSonarqube: true,
    dockerfile: "services/worker/Dockerfile",
    k8s_values_dir: "k8s_values/worker",
    base_image: "python:3.12-slim",
    test_dir: "tests",
    env_definitions: [
        development: [
            deploy_to: [
                abcdau: [
                    helm_context: "abcd-staging-apse2"
                ],
            ],
        ],
        staging: [
            deploy_to: [
                abcdau: [
                    helm_context: "abcd-staging-apse2"
                ],
            ],
        ],
        production: [
            deploy_to: [
                abcdau: [
                    helm_context: "abcd-production-apse2"
                ],
            ],
        ]
    ]
]

runPipeline([api, ui, worker], parallel: true)