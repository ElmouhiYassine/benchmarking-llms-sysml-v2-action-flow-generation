private import ScalarValues::*;

package CookingWorkflow {
    action def PrepareDinner {

        attribute isValid : Boolean;

        action gatherIngredients;
        action inspectProduce;
        action discardProduce;
        action boilWater;
        action chopVegetables;
        action serveDinner;

        first start then gatherIngredients;
        first gatherIngredients then inspectProduce;

        decide qualityDecision;
        first inspectProduce then qualityDecision;
        first qualityDecision;
            if isValid then cookingFork;
            else discardProduce;

        first discardProduce then done;

        fork cookingFork;
        first cookingFork then boilWater;
        first cookingFork then chopVegetables;

        join cookingJoin;
        first boilWater then cookingJoin;
        first chopVegetables then cookingJoin;

        first cookingJoin then serveDinner;
        first serveDinner then done;
    }
}
