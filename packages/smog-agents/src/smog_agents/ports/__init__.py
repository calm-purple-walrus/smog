"""The interfaces of the external dependencies that the workflows of smog-agents need, each with the errors it raises.
An adapter implements each.

Every method raises `smog.ports.DependencyError`, and nothing else, when its tool fails or answers something that
cannot be read."""
