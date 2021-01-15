from setuptools import find_packages, setup

INSTALL_REQS = [
    'flask==1.1.1',
    'vardb_schema>=0.16.0',
    'argparse-env==0.1.0',
    'PyJWT>=1.7.1,<2',
    'flask-smorest==0.25.0',
    'cryptography==2.6.1',
]

TEST_REQS = ['pytest', 'pytest-cov', 'openpyxl']

DEPLOYMENT_REQS = ['twine', 'm2r', 'uwsgi']

DEVELOPMENT_REQS = ['black', 'flake8']

setup(
    name='vardb_expression_api',
    version='0.0.1',
    maintainer='vardb',
    maintainer_email='vardb@bcgsc.ca',
    description='expression microservice',
    install_requires=INSTALL_REQS,
    extras_require={
        'dev': TEST_REQS + DEPLOYMENT_REQS + DEVELOPMENT_REQS,
        'test': TEST_REQS,
        'deploy': DEPLOYMENT_REQS,
    },
    tests_require=TEST_REQS,
    packages=find_packages(),
)
