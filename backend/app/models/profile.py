from pydantic import BaseModel, Field


class Role(BaseModel):
    title: str
    company: str | None = None
    start: str | None = Field(default=None, description="Start date as written, e.g. 2021-03")
    end: str | None = Field(default=None, description="End date as written, or 'present'")
    highlights: list[str] = Field(default_factory=list)


class Education(BaseModel):
    institution: str
    qualification: str | None = None
    year: str | None = None


class Project(BaseModel):
    name: str
    description: str | None = None
    technologies: list[str] = Field(default_factory=list)


class CandidateProfile(BaseModel):
    name: str | None = None
    headline: str | None = None
    total_years_experience: float | None = None
    roles: list[Role] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    notable_claims: list[str] = Field(
        default_factory=list, description="Quantified claims worth probing in the interview"
    )
    gaps_or_flags: list[str] = Field(
        default_factory=list, description="Career gaps, short tenures, inconsistencies"
    )


class ProfileSummary(BaseModel):
    """Short, display-safe view of the profile shown on the setup page."""

    headline: str | None
    total_years_experience: float | None
    recent_roles: list[str]
    top_skills: list[str]

    @classmethod
    def from_profile(cls, profile: CandidateProfile) -> "ProfileSummary":
        recent = [f"{r.title} at {r.company}" if r.company else r.title for r in profile.roles[:3]]
        return cls(
            headline=profile.headline,
            total_years_experience=profile.total_years_experience,
            recent_roles=recent,
            top_skills=profile.skills[:8],
        )
