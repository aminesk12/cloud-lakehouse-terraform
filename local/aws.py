"""Start the AWS simulator (moto) with two corrections, both about EMR Serverless.

- Terraform sends the engine name as "spark". AWS accepts that; moto only knows "SPARK".
- On AWS a new application is "CREATED" until its first job; moto says "STARTED".
"""
import sys

from moto.emrserverless.models import EMRServerlessBackend
from moto.server import main

original = EMRServerlessBackend.create_application


def create_application(self, **kwargs):
    kwargs["application_type"] = kwargs["application_type"].upper()
    application = original(self, **kwargs)
    application.state = "CREATED"
    return application


EMRServerlessBackend.create_application = create_application
main(sys.argv[1:])
