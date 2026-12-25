"""Start the AWS simulator, with one correction.

Terraform sends the engine name as "spark". AWS accepts that; moto only knows "SPARK".
"""
import sys

from moto.emrserverless.models import EMRServerlessBackend
from moto.server import main

original = EMRServerlessBackend.create_application


def create_application(self, **kwargs):
    kwargs["application_type"] = kwargs["application_type"].upper()
    return original(self, **kwargs)


EMRServerlessBackend.create_application = create_application
main(sys.argv[1:])
