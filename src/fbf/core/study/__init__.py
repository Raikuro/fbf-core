"""Study planning, configuration models, sweeps, and cohort generators."""

from __future__ import annotations

from fbf.core.study.builder import BuiltStudy, build_omy_study_plan, build_study_plan
from fbf.core.study.configuration import OmyStudyConfiguration, StudyConfiguration, load_yaml
from fbf.core.study.definition import StudyDefinition, StudyProvenance
from fbf.core.study.internal.accumulation import (
    AccumulationResult,
    run_accumulation_phase,
)
from fbf.core.study.internal.cohort.generator import CohortGenerator
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.experiment.definition import ExperimentDefinition
from fbf.core.study.internal.parameter.axis import ParameterAxis
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration
from fbf.core.study.internal.parameter.engine import ParameterSweepEngine
from fbf.core.study.internal.parameter.types import ParameterScalar
from fbf.core.study.parameter_grid import count_configurations
from fbf.core.study.plan import PlannedSimulationUnit, ResearchPlan

__all__ = [
    "AccumulationResult",
    "OmyStudyConfiguration",
    "StudyConfiguration",
    "build_omy_study_plan",
    "build_study_plan",
    "count_configurations",
    "BuiltStudy",
    "load_yaml",
    "ResearchPlan",
    "PlannedSimulationUnit",
    "CohortGenerator",
    "CohortSpecification",
    "ParameterSweepEngine",
    "ParameterConfiguration",
    "ParameterAxis",
    "ParameterScalar",
    "ExperimentDefinition",
    "run_accumulation_phase",
    "StudyDefinition",
    "StudyProvenance",
]
