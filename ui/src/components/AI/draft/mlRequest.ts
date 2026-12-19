/** The request the model gets for a model to train, from the person's own words. */
export function mlRequest(goal: string): string {
  const g = goal.trim();
  return [
    /[.!?]$/.test(g) ? g : `${g}.`,
    "Design it end to end: the features it needs (from the catalog's data, through bronze, silver and gold if they",
    "are missing), then an ML pipeline (type: ml) with feature engineering, training against a simple baseline and",
    "evaluation, with the split and hyperparameters declared in the pipeline.",
  ].join(" ");
}
