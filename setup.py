from setuptools import find_packages, setup

INSTALL_REQS = [
    'flask>=1.1.2,<2',
    'vardb_schema>=2.14.0',
    'argparse-env==0.1.0',
    'PyJWT>=2.0.1,<3',
    'flask-smorest>=0.25.0,<0.29.0',  # VDB-1200
    'cryptography>=3.3.1,<3.4.6',
    'pandas>=1.2.2,<3',
    'SQLAlchemy>=1.3.23,<1.4',
]

TEST_REQS = ['pytest', 'pytest-cov', 'openpyxl', 'scipy']

DEPLOYMENT_REQS = ['twine', 'm2r', 'uwsgi']

DEVELOPMENT_REQS = ['flake8>=3.9.1', 'black>=21.4b0']

setup(
    name='vardb_expression_api',
    version='1.6.2',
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
    python_requires='>=3.7.1',
)
