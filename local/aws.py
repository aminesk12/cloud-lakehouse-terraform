"""Start the AWS simulator (moto) with three corrections, all about EMR Serverless.

- Terraform sends the engine name as "spark". AWS accepts that; moto only knows "SPARK".
- On AWS a new application is "CREATED" until its first job; moto says "STARTED".
- moto forgets the processor architecture.
"""
import sys

from moto.emrserverless.models import EMRServerlessBackend
from moto.emrserverless.responses import EMRServerlessResponse
from moto.server import main

create_in_backend = EMRServerlessBackend.create_application
answer_create = EMRServerlessResponse.create_application


def create_application(self, **kwargs):
    kwargs["application_type"] = kwargs["application_type"].upper()
    application = create_in_backend(self, **kwargs)
    application.state = "CREATED"
    return application


def create_application_response(self):
    known = set(self.emrserverless_backend.applications)
    response = answer_create(self)
    for application_id in set(self.emrserverless_backend.applications) - known:
        application = self.emrserverless_backend.applications[application_id]
        application.architecture = self._get_param("architecture") or "X86_64"
    return response


EMRServerlessBackend.create_application = create_application
EMRServerlessResponse.create_application = create_application_response
main(sys.argv[1:])
