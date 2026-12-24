import React from 'react';

// Says plainly what the allergy filter did and did not do. `check` comes from the backend.
const AllergyNote = ({ check }) => {
  if (!check) return null;
  const { excluded = [], not_understood: notUnderstood = [], supported = [] } = check;
  if (excluded.length === 0 && notUnderstood.length === 0) return null;

  return (
    <div className="allergy-note">
      {notUnderstood.length > 0 ? (
        <p>
          <strong>We could not check this allergy: {notUnderstood.join(', ')}.</strong>{' '}
          No foods will be recommended until your profile only lists allergies we can check: {supported.join(', ')}.
          Please check the spelling and separate them with commas.
        </p>
      ) : (
        <p>Foods that usually contain these are left out: <strong>{excluded.join(', ')}</strong>.</p>
      )}
      <p>
        This is a help, not a medical guarantee. It is based on typical recipes, so always check the
        ingredients yourself and follow your doctor's advice.
      </p>
    </div>
  );
};

export default AllergyNote;
