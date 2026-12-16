export function policyMatches(recordedText, clauseText) {
  return (
    typeof recordedText === "string" &&
    typeof clauseText === "string" &&
    recordedText === clauseText
  );
}
