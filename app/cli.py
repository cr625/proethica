"""Installation commands for ProEthica."""

import click
from flask.cli import with_appcontext


@click.command("retry-pipeline-dispatches")
@with_appcontext
def retry_pipeline_dispatches():
    """Publish pipeline jobs awaiting delivery to the worker."""
    from kombu.exceptions import OperationalError
    from app.services.pipeline_state_manager.dispatch import recover_dispatches

    try:
        published = recover_dispatches()
    except OperationalError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Published {published} pipeline jobs.")


@click.command("seed-prompts")
@with_appcontext
def seed_prompts():
    """Install the initial section prompt templates in the configured database."""
    from app.utils.prompt_seeder import seed_initial_prompt_templates

    if not seed_initial_prompt_templates():
        raise click.ClickException("Could not seed prompt templates. Check the application log.")
    click.echo("Prompt templates are ready.")


@click.command("verify-nltk")
def verify_nltk():
    """Check the NLTK data used for text processing."""
    from app.utils.nltk_verification import verify_nltk_resources

    try:
        verify_nltk_resources()
    except RuntimeError as error:
        raise click.ClickException(str(error)) from error
    click.echo("NLTK resources are ready.")


@click.command("upgrade-schema")
@with_appcontext
def upgrade_schema_command():
    """Upgrade a restored ProEthica database to the current schema revision."""
    from app.models import db
    from app.schema import upgrade_schema

    with db.engine.begin() as connection:
        upgrade_schema(connection)
    click.echo("Database schema is current.")
